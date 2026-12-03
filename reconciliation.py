"""Statement-backed bank matching and manually reviewed tax evidence.
No bank feed, tax portal connection, or statutory certification is implied.
"""
import csv,io,hashlib,os
from datetime import datetime,timezone
from fastapi import Request,HTTPException,UploadFile,File
from fastapi.responses import Response
from pypdf import PdfReader
from engine import Invalid,clean,iso,money,month_date
from store import tx,by_id,by_ref,all_of,add,save,audit,blob,get_blob
import books


def bank_net(j):return sum(l['debit']-l['credit'] for l in j['lines'] if l['account']=='1120')
def match_bank(c,j,dt,ref,amount,actor):
    net=bank_net(j)
    if not net or j['source']=='bank_match' or dt<j['date'] or by_ref(c,'bank_match',j['id']):raise Invalid('No eligible unmatched movement.')
    if amount!=abs(net):raise Invalid('Bank amount does not match source movement.')
    key=ref.casefold();statement=by_ref(c,'bank_line',key)
    if statement and (statement['status']!='unmatched' or statement['date']!=dt or statement['net']!=net):raise Invalid('Imported statement date, direction or amount does not match.')
    if by_ref(c,'bank_reference',key):raise Invalid('Bank reference already matched.')
    lines=[books.line('1100',max(net,0),max(-net,0)),books.line('1120',max(-net,0),max(net,0))]
    posting=books.post(c,'bank_match','bank_match:'+j['id'],dt,lines,actor,'Reviewed bank reference: '+ref,j['flow']);add(c,'bank_match',{'journal_id':j['id'],'posting_id':posting['id'],'bank_reference':ref,'statement_id':statement['id'] if statement else None},j['id']);add(c,'bank_reference',{'posting_id':posting['id']},key)
    if statement:statement.update(status='matched',posting_id=posting['id'],journal_id=j['id']);save(c,'bank_line',statement)
    audit(c,actor,'bank.reconcile',posting['id']);return posting


def tax_summary(c,invoice_id,kind,amount,asof=None):
    rows=[x for x in all_of(c,'tax_evidence') if x['invoice_id']==invoice_id and x['kind']==kind and x['status'] in ('matched_evidence','discrepancy') and (not asof or x['date']<=asof and x.get('review_date','9999')<=asof)]
    if not rows:return 'unverified'
    last=max(rows,key=lambda x:x.get('reviewed_at',x.get('review_date','')));return 'matched_supplied_evidence' if last['status']=='matched_evidence' and last['amount']==amount and amount>0 else 'discrepancy_or_changed_book_amount'


def install(a):
    app=a.app
    def who(r):return a.get_actor(r)['email']
    def now():return a.today().isoformat()
    def confirm(d):
        if d.get('confirm') is not True:raise Invalid('Explicit review required.')
    @app.post('/api/banking/import')
    def bank_import(r:Request,d:dict):
        actor=who(r);confirm(d);source=clean(d.get('source',''),300);raw=clean(d.get('csv',''),300000)
        try:
            reader=csv.DictReader(io.StringIO(raw),strict=True)
            if reader.fieldnames!=['date','reference','credit','debit','description']:raise Invalid('CSV header must be date,reference,credit,debit,description.')
            lines=[];seen=set()
            for row in reader:
                if len(lines)>=2000 or None in row or any(v is None for v in row.values()):raise Invalid('Invalid CSV row or over 2,000 lines.')
                dt=iso(row['date']);ref=clean(row['reference'],150);cr=money(row['credit']);dr=money(row['debit']);key=ref.casefold()
                if dt>now() or (cr>0)==(dr>0) or key in seen:raise Invalid('Each line requires a unique reference, non-future date and exactly one positive credit/debit.')
                seen.add(key);lines.append(dict(date=dt,reference=ref,net=cr-dr,description=clean(row['description'],500,False)))
        except csv.Error:raise Invalid('Invalid CSV format.')
        if not lines:raise Invalid('No transactions in CSV.')
        sha=hashlib.sha256(raw.encode()).hexdigest()
        with tx() as c:
            previous=by_ref(c,'bank_import',sha)
            if previous:return previous
            batch=add(c,'bank_import',dict(source=source,sha=sha,account='1100',created_date=now(),line_count=len(lines),new_count=0),sha)
            for line in lines:
                key=line['reference'].casefold();prior=by_ref(c,'bank_line',key)
                if prior:
                    if any(prior[k]!=line[k] for k in ['date','net','description']):raise Invalid('Conflicting bank reference: '+line['reference'])
                    continue
                known=by_ref(c,'bank_reference',key);status='unmatched';posting_id=None
                if known:
                    j=by_id(c,'journal',known['posting_id']);cash=sum(l['debit']-l['credit'] for l in j['lines'] if l['account']=='1100') if j else None
                    if not j or j['date']!=line['date'] or cash!=line['net']:raise Invalid('Statement conflicts with earlier manual reconciliation: '+line['reference'])
                    status='matched';posting_id=j['id']
                if status=='unmatched' and any(x['ref']>=line['date'][:7] for x in all_of(c,'period_lock')):raise Invalid('New unmatched statement movement falls within frozen history; escalate for review.')
                add(c,'bank_line',dict(**line,account='1100',batch_id=batch['id'],status=status,posting_id=posting_id),key);batch['new_count']+=1
            save(c,'bank_import',batch);audit(c,actor,'bank.import',batch['id']);return batch
    @app.get('/api/banking')
    def bank_state(r:Request):
        who(r)
        with tx() as c:
            unmatched=[j for j in all_of(c,'journal') if bank_net(j) and not by_ref(c,'bank_match',j['id']) and j['source']!='bank_match'];lines=all_of(c,'bank_line');out=[]
            for l in lines:
                out.append({**l,'candidates':[{'id':j['id'],'date':j['date'],'memo':j['memo'],'net':bank_net(j)} for j in unmatched if l['status']=='unmatched' and bank_net(j)==l['net'] and j['date']<=l['date']]})
            return {'account':'1100','lines':out,'imports':all_of(c,'bank_import'),'unmatched_journals':[dict(id=j['id'],date=j['date'],memo=j['memo'],net=bank_net(j)) for j in unmatched]}
    @app.post('/api/banking/match')
    def bank_match(r:Request,d:dict):
        actor=who(r);confirm(d)
        with tx() as c:
            l=a.must(c,'bank_line',d.get('line_id'));j=a.must(c,'journal',d.get('journal_id'))
            return match_bank(c,j,l['date'],l['reference'],abs(l['net']),actor)

    async def evidence(r,actor,client_id,file):
        form=await r.form();dt=iso(form.get('date'));period=clean(form.get('period',''),7);month_date(period,1);kind=form.get('kind');amount=money(form.get('amount'));ref=clean(form.get('reference',''),180);content=await file.read(a.MAX_UPLOAD+1)
        if kind not in ('gst','tds') or not amount or dt>now() or period>now()[:7] or len(content)>a.MAX_UPLOAD or not content.startswith(b'%PDF'):raise Invalid('Use positive tax evidence amount, valid reporting period/date and PDF under 10 MB.')
        try:
            reader=PdfReader(io.BytesIO(content),strict=True)
            if reader.is_encrypted or len(reader.pages)>100 or len(reader.pages)<1:raise ValueError()
        except Exception:raise Invalid('Provide readable, unencrypted PDF evidence.')
        sha=hashlib.sha256(content).hexdigest()
        with tx() as c:
            inv=by_id(c,'invoice',form.get('invoice_id'))
            if not inv or inv['status']!='issued' or client_id and inv['client_id']!=client_id:raise HTTPException(404,'Invoice not found.')
            if dt<inv['issue_date']:raise Invalid('Tax evidence predates invoice.')
            key=inv['id']+':'+kind+':'+sha
            if by_ref(c,'tax_evidence',key):raise Invalid('This PDF was already submitted for this invoice and tax type.')
            bid=blob(c,'tax-evidence.pdf','application/pdf',content);row=add(c,'tax_evidence',dict(invoice_id=inv['id'],invoice_ref=inv['ref'],client_id=inv['client_id'],kind=kind,amount=amount,date=dt,period=period,reference=ref,blob_id=bid,sha=sha,status='submitted',submitted_by=actor,customer_submitted=bool(client_id)),key);audit(c,actor,'tax.evidence.submit',row['id']);return {'id':row['id'],'status':'submitted'}
    @app.post('/api/tax/evidence')
    async def admin_evidence(r:Request,file:UploadFile=File(...)):return await evidence(r,who(r),None,file)
    @app.post('/api/portal/tax-evidence')
    async def portal_evidence(r:Request,file:UploadFile=File(...)):
        s=a.portal_actor(r);return await evidence(r,s['email'],s['client_id'],file)
    @app.post('/api/tax/evidence/{id}/review')
    def review_evidence(r:Request,id:str,d:dict):
        actor=who(r);confirm(d);decision=d.get('decision');note=clean(d.get('note',''),600)
        if decision not in ('matched_evidence','discrepancy'):raise Invalid('Invalid evidence decision.')
        with tx() as c:
            e=a.must(c,'tax_evidence',id);inv=a.must(c,'invoice',e['invoice_id']);target=inv['gst'] if e['kind']=='gst' else inv['confirmed_tds']
            if e['status']!='submitted':raise Invalid('Reviewed evidence cannot be overwritten; submit new evidence.')
            if decision=='matched_evidence' and (not target or e['amount']!=target):raise Invalid('Evidence amount must equal the posted GST or confirmed TDS to mark as matched.')
            e.update(status=decision,review_date=now(),reviewed_at=datetime.now(timezone.utc).isoformat(),reviewed_by=actor,review_note=note,book_amount_at_review=target);save(c,'tax_evidence',e);audit(c,actor,'tax.evidence.review',id);return e
    @app.get('/api/tax/evidence')
    def admin_evidence_list(r:Request):
        who(r)
        with tx() as c:return all_of(c,'tax_evidence')
    @app.get('/api/portal/tax-evidence')
    def customer_evidence_list(r:Request):
        s=a.portal_actor(r)
        with tx() as c:
            return [{k:x.get(k) for k in ['id','invoice_ref','kind','amount','date','period','reference','status','review_date','book_amount_at_review','customer_submitted'] } for x in all_of(c,'tax_evidence') if x['client_id']==s['client_id']]

    @app.get('/api/portal/tax-evidence/{id}/pdf')
    def own_tax_pdf(r:Request,id:str):
        s=a.portal_actor(r)
        with tx() as c:
            e=by_id(c,'tax_evidence',id)
            if not e or e['client_id']!=s['client_id'] or not e['customer_submitted']:raise HTTPException(404,'Record not found.')
            b=get_blob(c,e['blob_id'])
            if not b:raise HTTPException(404,'Record not found.')
            return Response(b.data,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="tax-evidence.pdf"'})

    @app.get('/api/portal/tax-reconciliation.csv')
    def customer_tax_csv(r:Request,start:str,end:str):
        s=a.portal_actor(r);start,end=iso(start),iso(end)
        if start>end or end>now():raise Invalid('Select a valid non-future date range.')
        with tx() as c:
            invoices=[x for x in all_of(c,'invoice') if x['client_id']==s['client_id'] and x['status']=='issued' and start<=x['issue_date']<=end]
            payments=[x for x in all_of(c,'payment') if x['status']=='confirmed' and x['received_date']<=end];f=io.StringIO();w=csv.writer(f);w.writerow(['Invoice','Issue date','GST in books INR','Expected TDS INR','Recorded TDS INR (as of end)','GST supplied evidence','TDS supplied evidence','Official verification'])
            amt=lambda n:f'{n//100}.{n%100:02d}'
            for inv in invoices:
                tds=sum(p['tds'] for p in payments if p['invoice_id']==inv['id']);w.writerow([inv['ref'],inv['issue_date'],amt(inv['gst']),amt(inv['expected_tds']),amt(tds),tax_summary(c,inv['id'],'gst',inv['gst'],end),tax_summary(c,inv['id'],'tds',tds,end),'Not verified against statutory portal'])
        return Response(f.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="tax-reconciliation.csv"'})
