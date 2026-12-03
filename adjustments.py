"""Commercial credit notes and reviewed refunds. No tax adjustment or money movement API.
All authoritative amounts are integer paise. Posted adjustments never rewrite issued PDFs.
"""
import io,hashlib,re,csv
from fastapi import Request, UploadFile, File, HTTPException
from pypdf import PdfReader
from fastapi.responses import Response
from engine import Invalid, clean, money, iso
from store import tx, all_of, by_ref, by_id, add, save, blob, audit
import books


def credits(c, invoice_id, asof=None):
    return [x for x in all_of(c,'credit_note') if x['invoice_id']==invoice_id and (not asof or x['date']<=asof)]


def applied(c, invoice_id, asof=None):
    return sum(x['ar_credit'] for x in credits(c,invoice_id,asof))


def outstanding_refund(c, credit, asof=None):
    return credit['refund_due']-sum(x['amount'] for x in all_of(c,'customer_refund') if x['credit_id']==credit['id'] and (not asof or x['date']<=asof))


def refund_total(c, asof):
    return sum(outstanding_refund(c,x,asof) for x in all_of(c,'credit_note') if x['date']<=asof)


def own_records(c,client_id):
    notes=[x for x in all_of(c,'credit_note') if x['client_id']==client_id]
    refunds=[x for x in all_of(c,'customer_refund') if x['client_id']==client_id]
    return dict(credit_notes=[{k:x[k] for k in ('id','ref','invoice_ref','date','amount','ar_credit','refund_due','pdf_id')}|{'refund_open':outstanding_refund(c,x),'test_only':x.get('test_only',False)} for x in notes],refunds=[{k:x[k] for k in ('id','ref','credit_ref','date','amount','pdf_id')}|{'mode':x.get('mode','bank_reviewed')} for x in refunds],refund_open=sum(outstanding_refund(c,x) for x in notes),credited=sum(x['amount'] for x in notes),refunded=sum(x['amount'] for x in refunds))


def install(a):
    app=a.app
    def admin(r):return a.get_actor(r)['email']
    def confirm(d):
        if d.get('confirm') is not True:raise Invalid('Explicit review confirmation required.')
    @app.get('/api/adjustments')
    def state(r:Request):
        admin(r)
        with tx() as c:
            return dict(credits=[{**x,'refund_open':outstanding_refund(c,x)} for x in all_of(c,'credit_note')],refunds=all_of(c,'customer_refund'),rejections=all_of(c,'payment_rejection'))

    @app.get('/api/portal/adjustments.csv')
    def export_own_adjustments(r:Request,start:str,end:str):
        actor=a.portal_actor(r);start,end=iso(start),iso(end)
        if start>end or end>a.today().isoformat():raise Invalid('Select a non-future reporting period.')
        with tx() as c:own=own_records(c,actor['client_id'])
        f=io.StringIO();w=csv.writer(f);w.writerow(['Date','Reference','Type','Source reference','Amount INR','AR credit INR','Refund liability increase INR','Refund paid INR','Mode'])
        fmt=lambda n:f'{n//100}.{n%100:02d}'
        for x in own['credit_notes']:
            if start<=x['date']<=end:w.writerow([x['date'],x['ref'],'Commercial credit',x['invoice_ref'],fmt(x['amount']),fmt(x['ar_credit']),fmt(x['refund_due']),'0.00','TEST' if x['test_only'] else 'Reviewed'])
        for x in own['refunds']:
            if start<=x['date']<=end:w.writerow([x['date'],x['ref'],'Refund',x['credit_ref'],fmt(x['amount']),'0.00','0.00',fmt(x['amount']),x['mode']])
        notes=[x for x in own['credit_notes'] if x['date']<=end];refunds=[x for x in own['refunds'] if x['date']<=end];remaining=sum(x['refund_due'] for x in notes)-sum(x['amount'] for x in refunds)
        w.writerow([end,'Refund payable at cutoff','Separate liability','',fmt(remaining),'','','','Includes opening obligations'])
        return Response(f.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="commercial-adjustments.csv"'})

    @app.post('/api/adjustments/credits')
    async def credit(r:Request,file:UploadFile=File(...)):
        actor=admin(r);form=await r.form()
        if form.get('confirm')!='yes':raise Invalid('Confirm authorised commercial adjustment.')
        amount=money(form.get('amount'));reason=clean(form.get('reason',''),600);reference=clean(form.get('reference',''),120);dt=a.today().isoformat()
        if not amount or not a.issuer_ready():raise Invalid('Positive credit and verified issuer required.')
        raw=await file.read(a.MAX_UPLOAD+1)
        if len(raw)>a.MAX_UPLOAD or not raw.startswith(b'%PDF'):raise Invalid('Upload approval evidence PDF under 10 MB.')
        try:
            reader=PdfReader(io.BytesIO(raw),strict=True)
            if reader.is_encrypted or not 1<=len(reader.pages)<=100:raise ValueError()
        except Exception:raise Invalid('Readable unencrypted approval PDF required.')
        sha=hashlib.sha256(raw).hexdigest()
        with tx() as c:
            inv=a.must(c,'invoice',form.get('invoice_id'));cl=a.must(c,'client',inv['client_id']);cid=cl['id']
            if inv['status']!='issued' or not by_ref(c,'journal','invoice:'+inv['id']) or dt<inv['issue_date']:raise Invalid('Credit requires an issued, posted invoice.')
            if inv['gst'] or inv['expected_tds'] or inv['confirmed_tds']:raise Invalid('Tax or withholding-bearing credit notes require qualified tax adjustments; blocked.')
            if any(x['invoice_id']==inv['id'] and x['status']=='reported' for x in all_of(c,'payment')):raise Invalid('Resolve pending payment evidence before changing this invoice.')
            sandbox=any(p['invoice_id']==inv['id'] and p['mode']=='razorpay' and p['status']=='confirmed' for p in all_of(c,'payment'))
            if sandbox and not a.razor_ready():raise Invalid('Sandbox credit requires enabled test configuration.')
            link=by_ref(c,'razor_link',inv['id'])
            if link and link['status']!='paid':raise Invalid('Unresolved gateway payment link; reconcile provider before credit.')
            prev=credits(c,inv['id']);total=sum(x['amount'] for x in prev)
            if amount+total>inv['base']:raise Invalid('Credit exceeds remaining original invoice value.')
            key=inv['id']+':'+hashlib.sha256(reference.casefold().encode()).hexdigest()
            if by_ref(c,'credit_authority',key):raise Invalid('This adjustment authority was already used for this invoice.')
            if any(x['sha']==sha for x in prev):raise Invalid('This approval PDF was already used on this invoice.')
            recognised=sum(j['total'] for j in all_of(c,'journal') if j['ref'].startswith('recognition:'+inv['id']+':'))
            deferred=inv['base']-recognised-sum(x['deferred_reversal'] for x in prev)
            if deferred<0:raise Invalid('Deferred revenue requires reconciliation before credit.')
            drev=min(amount,deferred);rrev=amount-drev
            ar=min(amount,inv['balance']);due=amount-ar
            if due:
                # Do not recognise an obligation against unpaid or unverified cash; prior credits already reserve amounts.
                reserved=sum(x['refund_due'] for x in prev)
                if due+reserved>inv['received']:raise Invalid('Refund obligation exceeds confirmed funds.')
            ref=a.next_ref(c,'credit_note','CN');eid=blob(c,'credit-approval.pdf','application/pdf',raw)
            row=add(c,'credit_note',dict(invoice_id=inv['id'],invoice_ref=inv['ref'],client_id=cid,date=dt,amount=amount,ar_credit=ar,refund_due=due,deferred_reversal=drev,revenue_reversal=rrev,reason=reason,authority=reference,evidence_id=eid,sha=sha,test_only=sandbox),ref)
            j=books.post(c,'commercial_credit','commercial_credit:'+row['id'],dt,[books.line('2200',drev,party=cid),books.line('4100',rrev,party=cid),books.line('1200',credit=ar,party=cid),books.line('2220',credit=due,party=cid)],actor,'Commercial credit '+ref+' / '+inv['ref'])
            inv.update(credited=total+amount,balance=inv['balance']-ar,expected_balance=inv['balance']-ar,deferred=False,defer_note='');save(c,'invoice',inv)
            doc=a.base_doc('TEST commercial credit note' if sandbox else 'Commercial credit note',ref,dt,cl['name'],inv['period'],'Adjustment against '+inv['ref'],[('Original invoice value',inv['gross']),('Credit against receivable',ar),('Refund obligation created',due)],'Commercial credit',amount,extra=[('Remaining receivable',inv['balance'])],left='Authority: '+reference+'\n'+reason,right='Commercial adjustment only. Not a statutory GST credit note. Refund obligation is not proof of payment.')
            pid=blob(c,ref.replace('/','-')+'.pdf','application/pdf',a.pdf_render(doc));row.update(pdf_id=pid,posting_id=j['id']);save(c,'credit_note',row);add(c,'credit_authority',{'credit_id':row['id']},key);audit(c,actor,'credit.issue',row['id']);
            if not sandbox:a.queue(c,'credit:'+row['id'],cl['email'],'Hue Cycle Labs | '+ref,'Commercial credit note attached.',pid)
            return row

    @app.post('/api/adjustments/refunds')
    def refund(r:Request,d:dict):
        actor=admin(r);confirm(d);amount=money(d.get('amount'));note=clean(d.get('evidence',''),600)
        with tx() as c:
            credit=a.must(c,'credit_note',d.get('credit_id'));bank=a.must(c,'bank_line',d.get('line_id'));cl=a.must(c,'client',credit['client_id']);dt=bank['date']
            if credit.get('test_only'):raise Invalid('Sandbox credits require verified provider refund workflow.')
            if not amount or amount>outstanding_refund(c,credit):raise Invalid('Refund exceeds outstanding credit-note obligation.')
            if bank['status']!='unmatched' or by_ref(c,'bank_reference',bank['reference'].casefold()) or bank['net']!=-amount or not credit['date']<=dt<=a.today().isoformat():raise Invalid('Match an eligible statement debit of the same amount on or after the credit date.')
            if not a.issuer_ready():raise Invalid('Configure issuer before recording refund acknowledgement.')
            ref=a.next_ref(c,'customer_refund','RFD');row=add(c,'customer_refund',dict(credit_id=credit['id'],credit_ref=credit['ref'],client_id=cl['id'],invoice_id=credit['invoice_id'],date=dt,amount=amount,bank_reference=bank['reference'],line_id=bank['id'],evidence=note,mode='bank_reviewed'),ref)
            j=books.post(c,'customer_refund','customer_refund:'+row['id'],dt,[books.line('2220',amount,party=cl['id']),books.line('1100',credit=amount)],actor,'Reviewed bank refund '+ref)
            add(c,'bank_reference',dict(posting_id=j['id']),bank['reference'].casefold());bank.update(status='matched',posting_id=j['id']);save(c,'bank_line',bank)
            doc=a.base_doc('Refund acknowledgement',ref,a.today().isoformat(),cl['name'],dt,'Bank refund against '+credit['ref'],[('Credit note amount',credit['amount']),('Refunded in this transaction',amount)],'Verified refund',amount,extra=[('Remaining refund obligation',outstanding_refund(c,credit))],left='Bank reference: '+bank['reference'],right='Records reviewed bank debit. No transfer initiated by Finance.')
            pid=blob(c,ref.replace('/','-')+'.pdf','application/pdf',a.pdf_render(doc));row.update(posting_id=j['id'],pdf_id=pid);save(c,'customer_refund',row);audit(c,actor,'refund.confirm',row['id']);a.queue(c,'refund:'+row['id'],cl['email'],'Hue Cycle Labs | '+ref,'Refund acknowledgement attached.',pid);return row

    @app.post('/api/adjustments/gateway-refunds')
    def gateway_refund(r:Request,d:dict):
        actor=admin(r);confirm(d);rid=clean(d.get('provider_refund_id',''),100);note=clean(d.get('evidence',''),600)
        if not a.razor_ready() or not re.fullmatch(r'rfnd_[A-Za-z0-9]+',rid):raise Invalid('Valid Razorpay sandbox refund reference required.')
        # Read only: never submit a refund request to the payment provider.
        with tx() as c:
            credit=a.must(c,'credit_note',d.get('credit_id'));p=a.must(c,'payment',d.get('payment_id'))
            if p['invoice_id']!=credit['invoice_id'] or p['mode']!='razorpay' or p['status']!='confirmed' or not re.fullmatch(r'pay_[A-Za-z0-9]+',p['reference']) or by_ref(c,'provider_refund',rid):raise Invalid('Refund requires a distinct verified capture on the credited invoice.')
        remote=a.razor_request('GET','refunds/'+rid);payment=a.razor_request('GET','payments/'+p['reference']);amount=remote.get('amount')
        if remote.get('id')!=rid or remote.get('entity')!='refund' or remote.get('payment_id')!=p['reference'] or remote.get('currency')!='INR' or remote.get('status')!='processed' or type(amount)!=int or amount<=0 or payment.get('id')!=p['reference'] or payment.get('status') not in ('captured','refunded') or payment.get('currency')!='INR' or payment.get('amount')!=p['amount'] or type(payment.get('amount_refunded'))!=int:raise Invalid('Provider refund is not verified against the captured payment.')
        dt=a.today().isoformat()
        with tx() as c:
            credit=a.must(c,'credit_note',credit['id']);p=a.must(c,'payment',p['id']);cl=a.must(c,'client',credit['client_id'])
            previous=sum(x['amount'] for x in all_of(c,'customer_refund') if x.get('payment_id')==p['id'] and x.get('mode')=='razorpay_test')
            if by_ref(c,'provider_refund',rid) or amount>outstanding_refund(c,credit) or not credit['date']<=dt or previous+amount>min(p['amount'],payment['amount_refunded']) or payment['amount_refunded']>p['amount']:raise Invalid('Refund exceeds reviewed liability or verified provider amount, or was already posted.')
            if not a.issuer_ready():raise Invalid('Configure issuer before recording refund acknowledgement.')
            ref=a.next_ref(c,'customer_refund','RFD');row=add(c,'customer_refund',dict(credit_id=credit['id'],credit_ref=credit['ref'],client_id=cl['id'],invoice_id=credit['invoice_id'],date=dt,amount=amount,mode='razorpay_test',payment_id=p['id'],provider_refund_id=rid,provider_created_at=remote.get('created_at'),evidence=note),ref)
            j=books.post(c,'gateway_refund','gateway_refund:'+row['id'],dt,[books.line('2220',amount,party=cl['id']),books.line('1130',credit=amount)],actor,'TEST / verified processed refund '+rid)
            doc=a.base_doc('TEST refund acknowledgement',ref,dt,cl['name'],dt,'Sandbox refund against '+credit['ref'],[('Credit amount',credit['amount']),('Provider verified refund',amount)],'Test refund amount',amount,extra=[('Remaining refund obligation',outstanding_refund(c,credit))],left='Sandbox reference: '+rid,right='TEST ONLY. Provider processed status reviewed on accounting date. Not evidence of real funds or bank settlement.')
            pid=blob(c,ref.replace('/','-')+'.pdf','application/pdf',a.pdf_render(doc));row.update(posting_id=j['id'],pdf_id=pid);save(c,'customer_refund',row);add(c,'provider_refund',dict(refund_id=row['id']),rid);audit(c,actor,'gateway.test_refund',row['id']);return row

    @app.post('/api/adjustments/payments/{id}/reject')
    def reject(r:Request,id:str,d:dict):
        actor=admin(r);confirm(d);reason=clean(d.get('reason',''),600)
        with tx() as c:
            p=a.must(c,'payment',id)
            if p['status']!='reported' or by_ref(c,'journal','receipt:'+id):raise Invalid('Only unposted reported payments can be rejected.')
            p.update(status='rejected');save(c,'payment',p);row=add(c,'payment_rejection',dict(payment_id=id,date=a.today().isoformat(),reason=reason,actor=actor),id);audit(c,actor,'payment.reject',id);return row

    @app.post('/api/banking/group-match')
    def group_match(r:Request,d:dict):
        actor=admin(r);confirm(d);ids=d.get('journal_ids');note=clean(d.get('evidence',''),600)
        if not isinstance(ids,list) or not 2<=len(ids)<=100 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):raise Invalid('Select 2–100 distinct unmatched source movements.')
        with tx() as c:
            bank=a.must(c,'bank_line',d.get('line_id'));dt=bank['date'];key=bank['reference'].casefold();js=[a.must(c,'journal',i) for i in ids];nets=[sum(l['debit']-l['credit'] for l in j['lines'] if l['account']=='1120') for j in js]
            if bank['status']!='unmatched' or by_ref(c,'bank_reference',key) or any(j['date']>dt or j['source']=='bank_match' or by_ref(c,'bank_match',j['id']) for j in js):raise Invalid('Bank line or source movement already matched or not eligible.')
            if any(n*bank['net']<=0 for n in nets) or sum(nets)!=bank['net'] or len({j['flow'] for j in js})!=1:raise Invalid('Same direction, same cash-flow class and exact total required.')
            net=bank['net'];posting=books.post(c,'bank_match','bank_group:'+bank['id'],dt,[books.line('1100',max(net,0),max(-net,0)),books.line('1120',max(-net,0),max(net,0))],actor,'Reviewed grouped reconciliation '+bank['reference'],js[0]['flow'])
            for j in js:add(c,'bank_match',dict(journal_id=j['id'],posting_id=posting['id'],bank_reference=bank['reference'],statement_id=bank['id']),j['id'])
            add(c,'bank_reference',dict(posting_id=posting['id']),key);bank.update(status='matched',posting_id=posting['id'],journal_ids=ids);save(c,'bank_line',bank);row=add(c,'bank_group',dict(line_id=bank['id'],journal_ids=ids,posting_id=posting['id'],net=net,date=dt,evidence=note),bank['id']);audit(c,actor,'bank.group_match',row['id']);return row
