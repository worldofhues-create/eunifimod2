"""Reviewed management-book payroll. No inferred legal rates or automatic wage deductions."""
from fastapi import Request, HTTPException
from engine import Invalid, money, iso, clean, month_date
from store import tx,all_of,by_id,by_ref,add,save,audit
from chart import PAYROLL_COMPONENT_ACCOUNTS as CODES
import books, treasury, statutory, controls

KIND='payroll_review'

def components(value):
    if not isinstance(value,dict) or set(value)-set(CODES):raise Invalid('Use only supported reviewed liability categories.')
    return {k:money(value.get(k,'0')) for k in CODES}

def prepare(c,a,d):
    emp=a.must(c,'employee',d.get('employee_id'));period=d.get('period');last=month_date(period,31).isoformat();dt=iso(d.get('date'))
    if emp['status']!='active' or period<emp['start'][:7] or dt!=last or dt>a.today().isoformat():raise Invalid('Select an active employee and completed payroll month; use period end posting date.')
    treasury.ensure_open(c,dt);key=emp['id']+':'+period
    if by_ref(c,'payroll',key) or any(x['facts'].get('key')==key and x['status']=='pending' for x in all_of(c,KIND)):raise Invalid('Payroll exists or awaits review.')
    e=statutory.evidence(c,d.get('document_id'),'payroll_review')
    earnings=money(d.get('earnings','0'));reim=money(d.get('reimbursements','0'));ded=components(d.get('deductions',{}));employer=components(d.get('employer',{}))
    if employer['income_tax'] or employer['professional_tax']:raise Invalid('Employer contributions cannot be classified as employee income/professional tax in this workflow.')
    gross=emp['gross'];net=gross+earnings+reim-sum(ded.values())
    if net<=0 or sum(ded.values())>gross+earnings:raise Invalid('Require positive net salary and deductions within earnings.')
    return dict(employee_id=emp['id'],employee_name=emp['name'],key=key,period=period,date=dt,gross=gross,earnings=earnings,reimbursements=reim,deductions=ded,employer=employer,net=net,document_id=e['id'],document_sha=e['sha'],reason=clean(d.get('reason',''),600))

def paid_amounts(f):return {k:f['deductions'][k]+f['employer'][k] for k in CODES}

def balances(c,end):
    return {k:sum(paid_amounts(x['facts'])[k] for x in all_of(c,KIND) if x['kind']=='accrual' and x['status']=='approved' and x['date']<=end)-sum(x['facts']['amount'] for x in all_of(c,KIND) if x['kind']=='deposit' and x['status']=='approved' and x['date']<=end and x['facts']['category']==k) for k in CODES}

def deposit_facts(c,a,d):
    dt=iso(d.get('date'));treasury.ensure_open(c,dt)
    if dt>a.today().isoformat():raise Invalid('Future settlement prohibited.')
    k=d.get('category');amt=money(d.get('amount'));l=treasury.available_line(c,d.get('line_id'));e=statutory.evidence(c,d.get('document_id'),'payroll_deposit')
    if k not in CODES or not amt or amt>balances(c,dt).get(k,0) or l['date']!=dt or l['net']!=-amt:raise Invalid('Deposit requires an exact bank debit and sufficient reviewed liability at cutoff.')
    # Do not permit retrospective deposits before an already settled category event.
    if any(x['kind']=='deposit' and x['status']=='approved' and x['facts']['category']==k and x['date']>dt for x in all_of(c,KIND)):raise Invalid('Deposit predates an existing settlement; controlled correction required.')
    if any(x['kind']=='deposit' and x['status']=='approved' and x['facts']['document_sha']==e['sha'] for x in all_of(c,KIND)):raise Invalid('Deposit document already used.')
    return dict(category=k,amount=amt,line_id=l['id'],account=l['account'],document_id=e['id'],document_sha=e['sha'],date=dt,reason=clean(d.get('reason',''),600))

def rupees(n):return f'{n//100}.{n%100:02d}'

def post_payroll(c,a,f,who):
    # Recheck employment, cutoff and source document at approval. Ignore the proposal itself.
    emp=a.must(c,'employee',f['employee_id']);treasury.ensure_open(c,f['date']);e=statutory.evidence(c,f['document_id'],'payroll_review')
    if emp['status']!='active' or emp['gross']!=f['gross'] or e['sha']!=f['document_sha'] or by_ref(c,'payroll',f['key']):raise Invalid('Payroll facts changed; reject and prepare again.')
    if f['date']>a.today().isoformat():raise Invalid('Period has not completed.')
    p=add(c,'payroll',dict(employee_id=f['employee_id'],employee_name=f['employee_name'],period=f['period'],gross=f['gross'],earnings=f['earnings'],deductions=sum(f['deductions'].values()),reimbursements=f['reimbursements'],net=f['net'],reason=f['reason'],status='approved',pdf_id=None,accounting_date=f['date'],structured=True,components=f['deductions'],employer_components=f['employer'],source_sha=f['document_sha']),f['key'])
    lines=[books.line('5100',f['gross']+f['earnings']),books.line('5110',f['reimbursements']),books.line('5120',sum(f['employer'].values())),books.line('2400',credit=f['net'],party=f['employee_id'])]+[books.line(CODES[k],credit=v) for k,v in paid_amounts(f).items()]
    j=books.post(c,'payroll','payroll:'+p['id'],f['date'],lines,who,'Reviewed structured payroll '+f['period']);return p,j

def pay(c,p,d,dt,who):
    # No money movement: record an existing, independently imported bank debit.
    l=treasury.available_line(c,d.get('bank_line_id'))
    if p['net']<=0 or l['date']!=dt or l['net']!=-p['net'] or l['reference']!=d.get('reference'):raise Invalid('Structured salary settlement requires matching imported bank debit and reference.')
    j=books.post(c,'salary_payment','salary_payment:'+p['id'],dt,[books.line('2400',p['net'],party=p['employee_id']),books.line(l['account'],credit=p['net'])],who,'Reviewed salary settlement '+p['period']);treasury.matched(c,l,j)

def summary(c,start,end,tb):
    bb=balances(c,end);p=[x for x in all_of(c,'payroll') if x.get('structured') and start<=x.get('accounting_date','')<=end]
    controls={k:{'book':-tb.get(code,0),'register':bb[k],'reconciled':-tb.get(code,0)==bb[k]} for k,code in CODES.items()}
    return dict(controls=controls,structured_payroll_count=len(p),gross=sum(x['gross']+x['earnings'] for x in p),employer_cost=sum(sum(x['employer_components'].values()) for x in p),reimbursements=sum(x['reimbursements'] for x in p),deductions=sum(x['deductions'] for x in p),net=sum(x['net'] for x in p),pending=sum(x['status']=='pending' and x['date']<=end for x in all_of(c,KIND)),qualification='Reviewed amounts only. No automatic statutory calculation, eligibility, return or payment instruction.')

def blockers(s):return (['Structured payroll liability differs from reviewed register.'] if any(not x['reconciled'] for x in s['controls'].values()) else [])+(['Structured payroll review remains pending.'] if s['pending'] else [])

def install(a):
    @a.app.get('/api/advanced-payroll')
    def state(r:Request):
        a.get_actor(r)
        with tx() as c:return {'reviews':all_of(c,KIND),'categories':list(CODES),'employees':[dict(id=x['id'],name=x['name'],gross=x['gross']) for x in all_of(c,'employee') if x['status']=='active'],'documents':[x for x in all_of(c,'statutory_document') if x['kind'] in ('payroll_review','payroll_deposit')],'lines':[{**x,'account':x.get('account','1100')} for k in ('bank_line','treasury_line') for x in all_of(c,k) if x['status']=='unmatched' and x['net']<0]}
    @a.app.post('/api/advanced-payroll/reviews')
    def submit(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d);kind=d.get('kind')
        with tx() as c:
            if kind=='accrual':f=prepare(c,a,d)
            elif kind=='deposit':f=deposit_facts(c,a,d)
            else:raise Invalid('Unknown payroll review.')
            p=add(c,KIND,dict(kind=kind,facts=f,date=f['date'],prepared_by=s['email'],status='pending'));audit(c,s['email'],'payroll.review.prepare',p['id']);return p
    @a.app.post('/api/advanced-payroll/reviews/{id}/decision')
    def decide(r:Request,id:str,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        with tx() as c:
            p=a.must(c,KIND,id);f=p['facts'];choice=d.get('decision')
            if p['prepared_by']==s['email']:raise HTTPException(403,'Independent payroll reviewer required.')
            if p['status']!='pending' or choice not in ('approve','reject'):raise Invalid('Review not pending or invalid decision.')
            note=clean(d.get('note',''),600)
            if choice=='approve':
                if p['kind']=='accrual':row,j=post_payroll(c,a,f,s['email']);p['payroll_id']=row['id']
                else:
                    new=deposit_facts(c,a,{**f,'amount':rupees(f['amount'])})
                    if new!=f:raise Invalid('Deposit evidence changed.')
                    j=books.post(c,'payroll_deposit','payroll_deposit:'+id,f['date'],[books.line(CODES[f['category']],f['amount']),books.line(f['account'],credit=f['amount'])],s['email'],f['reason']);treasury.matched(c,treasury.available_line(c,f['line_id']),j)
                p['journal_id']=j['id']
            p.update(status='approved' if choice=='approve' else 'rejected',reviewer=s['email'],note=note);save(c,KIND,p);audit(c,s['email'],'payroll.review.'+p['status'],id);return p
