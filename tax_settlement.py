"""R12: reviewed accounting of supplier withholding deposits and book ITC reversals.
No government authentication, payments, filings, automatic applicability or credit claim.
All new accounting paths are atomic and require different named administrators.
"""
from fastapi import Request, HTTPException
from engine import Invalid, clean, money, iso
from store import tx, all_of, by_id, by_ref, add, save, audit
import statutory, books, reconciliation


def outstanding(c, asof, exclude=None):
    purchases=[p for p in all_of(c,'statutory_purchase') if p['status']=='approved' and p['date']<=asof and p.get('withheld',0)>0]
    deposits=[p for p in all_of(c,'statutory_tds_deposit') if p['status']=='approved' and p['date']<=asof and p['id']!=exclude]
    return [dict(purchase_id=p['id'],vendor_id=p['vendor_id'],vendor=p['vendor_name'],reference=p['reference'],date=p['date'],due_date=p['tds_deposit_due'],act=p['tds_act'],code=p['tds_code'],withheld=p['withheld'],settled=sum(a['amount'] for d in deposits for a in d['allocations'] if a['purchase_id']==p['id']),open=p['withheld']-sum(a['amount'] for d in deposits for a in d['allocations'] if a['purchase_id']==p['id'])) for p in purchases]


def itc_reversed(c,itc_id,asof=None,exclude=None):
    rows=[x for x in all_of(c,'statutory_itc_reversal') if x['itc_id']==itc_id and x['status']=='approved' and x['id']!=exclude and (not asof or x['date']<=asof)]
    return {k:sum(x['components'][k] for x in rows) for k in ('cgst','sgst','igst','total')}


def balance_summary(c,start,end,tb=None):
    rows=outstanding(c,end);rev=[x for x in all_of(c,'statutory_itc_reversal') if x['status']=='approved' and start<=x['date']<=end];itc=[x for x in all_of(c,'statutory_itc') if x['status']=='approved' and x['date']<=end]
    itc_sub=sum(x['amount']-itc_reversed(c,x['id'],end)['total'] for x in itc)
    tds_sub=sum(x['open'] for x in rows)
    if tb is None:tb={x['account']:x['closing'] for x in books.statements(c,start,end)['trial_balance']}
    return dict(tds_withheld=sum(x['withheld'] for x in rows if start<=x['date']),tds_deposited=sum(d['amount'] for d in all_of(c,'statutory_tds_deposit') if d['status']=='approved' and start<=d['date']<=end),tds_open=tds_sub,tds_overdue=sum(x['open'] for x in rows if x['due_date']<end),tds_control=dict(book=-tb['2310'],subledger=tds_sub,reconciled=-tb['2310']==tds_sub),itc_reversed={k:sum(x['components'][k] for x in rev) for k in ('cgst','sgst','igst','total')},itc_control=dict(book=tb['1220'],subledger=itc_sub,reconciled=tb['1220']==itc_sub),qualification='Reviewed book records only. Opening/migrated balances and any tax activity outside the qualified subledger must be reconciled separately; no statutory claim or deposit verification from government.')


def deposit_facts(c,d,now,exclude=None,stored=False):
    dt=statutory.actual(d.get('date'),now);e=statutory.evidence(c,d.get('document_id'),'tds_challan');ref=clean(d.get('reference',''),120);line=by_id(c,'bank_line',d.get('bank_line_id'))
    if not line or line.get('account')!='1100' or line['status']!='unmatched' or line['date']!=dt or line['net']>=0 or by_ref(c,'bank_reference',line['reference'].casefold()):raise Invalid('Select an unmatched imported primary-bank debit on the reviewed deposit date.')
    raw=d.get('allocations');rows={x['purchase_id']:x for x in outstanding(c,now,exclude)};alloc=[];seen=set()
    if not isinstance(raw,list) or not 1<=len(raw)<=50:raise Invalid('Allocate the principal-only challan to 1–50 supplier deductions.')
    for item in raw:
        if not isinstance(item,dict):raise Invalid('Invalid allocation.')
        pid=item.get('purchase_id')
        if not isinstance(pid,str) or pid in seen or pid not in rows:raise Invalid('Select distinct posted supplier deductions.')
        p=rows[pid];amt=item.get('amount') if stored else money(item.get('amount'))
        if type(amt)!=int or not 0<amt<=p['open'] or p['date']>dt:raise Invalid('Allocation exceeds outstanding principal or predates deduction.')
        seen.add(pid);alloc.append(dict(purchase_id=pid,amount=amt))
    groups={(rows[x['purchase_id']]['act'],rows[x['purchase_id']]['code']) for x in alloc}
    if len(groups)!=1:raise Invalid('Use one reviewed Act and withholding category per challan.')
    act,code=groups.pop();total=sum(x['amount'] for x in alloc)
    if total!=-line['net']:raise Invalid('Allocated principal must equal the imported bank debit; separate interest, penalties and mixed challans are outside scope.')
    if any(x['id']!=exclude and x['status']!='rejected' and (x['reference'].casefold()==ref.casefold() or x['document_sha']==e['sha'] or x['bank_line_id']==line['id']) for x in all_of(c,'statutory_tds_deposit')):raise Invalid('Challan reference, document or bank debit already used or pending.')
    # Reject backdated settlements that would conflict with a later approved allocation.
    if any(x['status']=='approved' and x['date']>dt and any(a['purchase_id'] in seen for a in x['allocations']) for x in all_of(c,'statutory_tds_deposit')):raise Invalid('Deposit cannot predate a later posted allocation for the same deduction.')
    return dict(date=dt,document_id=e['id'],document_sha=e['sha'],reference=ref,bank_line_id=line['id'],bank_reference=line['reference'],allocations=alloc,amount=total,act=act,code=code,reason=clean(d.get('reason',''),800))


def reversal_facts(c,d,now,exclude=None,stored=False):
    dt=statutory.actual(d.get('date'),now);itc=by_id(c,'statutory_itc',d.get('itc_id'));e=statutory.evidence(c,d.get('document_id'),'itc_reversal')
    if not itc or itc['status']!='approved' or dt<itc['date']:raise Invalid('Select an approved book ITC entry and a date on or after its posting.')
    if any(x['id']!=exclude and x['status']=='pending' and x['itc_id']==itc['id'] for x in all_of(c,'statutory_itc_reversal')):raise Invalid('Resolve the pending reversal first.')
    if any(x['id']!=exclude and x['status']!='rejected' and x['document_sha']==e['sha'] for x in all_of(c,'statutory_itc_reversal')):raise Invalid('Reversal evidence already used or pending.')
    if any(x['status']=='approved' and x['itc_id']==itc['id'] and x['date']>dt for x in all_of(c,'statutory_itc_reversal')):raise Invalid('Reversal cannot predate a later approved reversal.')
    prior=itc_reversed(c,itc['id'],exclude=exclude);components={}
    for k in ('cgst','sgst','igst'):
        n=d['components'].get(k) if stored else money(d.get(k,'0'))
        if type(n)!=int or n<0 or n>itc['components'][k]-prior[k]:raise Invalid('Component exceeds unreversed book credit.')
        components[k]=n
    components['total']=sum(components.values())
    if not components['total']:raise Invalid('Positive book reversal amount required.')
    return dict(date=dt,itc_id=itc['id'],purchase_id=itc['purchase_id'],document_id=e['id'],document_sha=e['sha'],components=components,amount=components['total'],reason=clean(d.get('reason',''),800))


def install(a):
    def actor(r):
        s=a.get_actor(r)
        if s['role'] not in ('owner','administrator'):raise HTTPException(403,'Named administrator required.')
        return s['email']
    def now():return a.today().isoformat()
    @a.app.get('/api/statutory/settlement-state')
    def state(r:Request):
        actor(r)
        with tx() as c:return dict(withholding=outstanding(c,now()),controls=balance_summary(c,now()[:7]+'-01',now()),itc_remaining=[dict(id=x['id'],components={k:x['components'][k]-itc_reversed(c,x['id'])[k] for k in ('cgst','sgst','igst','total')}) for x in all_of(c,'statutory_itc') if x['status']=='approved'])
    @a.app.post('/api/statutory/deposits')
    def prepare_deposit(r:Request,d:dict):
        who=actor(r);statutory.confirm(d)
        with tx() as c:
            row=add(c,'statutory_tds_deposit',dict(**deposit_facts(c,d,now()),status='pending',prepared_by=who));audit(c,who,'statutory.deposit.prepare',row['id']);return row
    @a.app.post('/api/statutory/deposits/{id}/decision')
    def review_deposit(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_tds_deposit',id)
            if d.get('decision')=='approve':
                facts=deposit_facts(c,row,now(),id,True)
                if any(row[k]!=v for k,v in facts.items()):raise Invalid('Deposit evidence changed; prepare a new review.')
            statutory.decide(c,row,d,who,'statutory_tds_deposit')
            if row['status']=='approved':
                entries=[books.line('2310',x['amount'],party=a.must(c,'statutory_purchase',x['purchase_id'])['vendor_id']) for x in row['allocations']]
                j=books.post(c,'tds_deposit','tds_deposit:'+id,row['date'],entries+[books.line('1120',credit=row['amount'])],who,'Reviewed withholding principal deposit '+row['reference']);bank=reconciliation.match_bank(c,j,row['date'],row['bank_reference'],row['amount'],who)
                row.update(journal_id=j['id'],bank_posting_id=bank['id']);save(c,'statutory_tds_deposit',row)
            return row
    @a.app.post('/api/statutory/itc-reversals')
    def prepare_reversal(r:Request,d:dict):
        who=actor(r);statutory.confirm(d)
        with tx() as c:
            row=add(c,'statutory_itc_reversal',dict(**reversal_facts(c,d,now()),status='pending',prepared_by=who));audit(c,who,'statutory.itc_reversal.prepare',row['id']);return row
    @a.app.post('/api/statutory/itc-reversals/{id}/decision')
    def review_reversal(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_itc_reversal',id)
            if d.get('decision')=='approve':
                facts=reversal_facts(c,row,now(),id,True)
                if any(row[k]!=v for k,v in facts.items()):raise Invalid('Reversal evidence changed; prepare a new review.')
                if next(x['closing'] for x in books.statements(c,row['date'],row['date'])['trial_balance'] if x['account']=='1220')<row['amount']:raise Invalid('Insufficient book input-credit balance at posting date.')
            statutory.decide(c,row,d,who,'statutory_itc_reversal')
            if row['status']=='approved':
                j=books.post(c,'itc_reversal','itc_reversal:'+id,row['date'],[books.line('5200',row['amount']),books.line('1220',credit=row['amount'])],who,'Reviewed book ITC reversal / not statutory filing');row['journal_id']=j['id'];save(c,'statutory_itc_reversal',row)
            return row
