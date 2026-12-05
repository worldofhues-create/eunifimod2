"""R13: bounded INR multi-bank and fixed asset management-book workflows.
No bank instruction, tax determination, live feed or statutory depreciation.
All proposals revalidate source facts at independent approval inside one tx.
"""
import csv,io,hashlib
from datetime import date
from fastapi import Request, HTTPException
from engine import Invalid, clean, money, iso, bounds_int, month_date
from store import tx, all_of, by_ref, by_id, add, save, audit
from chart import BANK_SLOTS
import books, reconciliation, statutory

REVIEW='asset_treasury_review'
PRIMARY='1100'

def account(c,code):
    if code==PRIMARY:return dict(account=PRIMARY,label='Primary bank',alias='primary')
    p=by_ref(c,'treasury_account',code)
    if code not in BANK_SLOTS or not p:raise Invalid('Select a mapped INR bank account.')
    return p

def available_line(c,id):
    l=by_id(c,'bank_line',id)
    if l and 'account' not in l:l={**l,'account':PRIMARY}
    if not l:l=by_id(c,'treasury_line',id)
    if not l or l['status']!='unmatched':raise Invalid('Select an unmatched imported bank line.')
    code=l['account'];account(c,code)
    if code==PRIMARY and by_ref(c,'bank_reference',l['reference'].casefold()):raise Invalid('Bank reference already matched.')
    return l

def matched(c,l,j,source=None):
    kind='bank_line' if l['account']==PRIMARY else 'treasury_line'
    if kind=='bank_line':add(c,'bank_reference',dict(posting_id=j['id']),l['reference'].casefold())
    l.update(status='matched',posting_id=j['id'],journal_id=source or j['id']);save(c,kind,l)

def month_index(m):return int(m[:4])*12+int(m[5:7])-1

def month_key(n):return f'{n//12:04d}-{n%12+1:02d}'

def first_month(in_service):return month_index(in_service[:7])+(in_service[8:]!='01')

def last_closed_month(dt):
    return month_index(dt[:7])-(dt!=month_date(dt[:7],31).isoformat())

def target(asset,through):
    """Cumulative straight-line depreciation, rounded to paise at each month end.
    Residual is never breached and the final month allocates all remaining paise.
    """
    n=max(0,min(asset['months'],through-first_month(asset['in_service'])+1))
    dep=asset['cost']-asset['residual'];return (dep*n*2+asset['months'])//(asset['months']*2)

def approved(c,kind,asof=None):return [x for x in all_of(c,REVIEW) if x['kind']==kind and x['status']=='approved' and (asof is None or x['date']<=asof)]

def asset_events(c,id,kind,asof=None):return [x for x in approved(c,kind,asof) if x['facts']['asset_id']==id]

def require_asset(c,id):
    a=by_id(c,REVIEW,id)
    if not a or a['kind']!='acquire' or a['status']!='approved' or asset_events(c,id,'dispose'):raise Invalid('Select an active approved asset.')
    return a['facts']

def ensure_open(c,dt):
    cutoff=by_ref(c,'migration_cutoff','opening')
    if (cutoff and dt<=cutoff['date']) or any(x['ref']>=dt[:7] for x in all_of(c,'period_lock')):raise Invalid('Event falls in frozen or migrated history.')

def document(c,id,kind):
    e=statutory.evidence(c,id,kind)
    return dict(document_id=e['id'],document_sha=e['sha'])

def facts(c,kind,d,now):
    if kind not in ('transfer','match','acquire','depreciate','dispose'):raise Invalid('Unsupported review type.')
    dt=statutory.actual(d.get('date'),now);ensure_open(c,dt)
    f=dict(date=dt,reason=clean(d.get('reason',''),800))
    if kind=='transfer':
        dr=available_line(c,d.get('debit_line_id'));cr=available_line(c,d.get('credit_line_id'))
        if dr['account']==cr['account'] or dr['date']!=dt or cr['date']!=dt or dr['net']>=0 or cr['net']!=-dr['net']:raise Invalid('Transfer requires equal opposite imported lines on the same date in different mapped accounts.')
        return dict(**f,debit_line_id=dr['id'],credit_line_id=cr['id'],from_account=dr['account'],to_account=cr['account'],amount=cr['net'])
    if kind=='match':
        l=available_line(c,d.get('line_id'));j=by_id(c,'journal',d.get('journal_id'))
        if l['account']==PRIMARY or l['date']!=dt or not j or j['source']=='bank_match' or j['date']>dt or reconciliation.bank_net(j)!=l['net'] or by_ref(c,'bank_match',j['id']):raise Invalid('Select a secondary bank line matching one eligible clearing journal exactly.')
        return dict(**f,line_id=l['id'],journal_id=j['id'],account=l['account'],net=l['net'])
    if kind=='acquire':
        l=available_line(c,d.get('line_id'));cost=money(d.get('cost'));res=money(d.get('residual'));months=bounds_int(d.get('months'),1,600);service=statutory.actual(d.get('in_service'),now);tag=clean(d.get('tag',''),80).upper()
        if l['date']!=dt or l['net']!=-cost or not cost or res>=cost or cost-res<months or service<dt:raise Invalid('Require exact cash purchase, service date on/after purchase, valid residual and useful life.')
        if d.get('no_tax_or_withholding') is not True:raise Invalid('Only reviewed purchases without GST/TDS accounting implications are supported.')
        e=document(c,d.get('document_id'),'asset_purchase')
        if any(x['facts']['tag']==tag or x['facts']['document_sha']==e['document_sha'] for x in approved(c,'acquire')):raise Invalid('Asset tag or purchase evidence already capitalised.')
        return dict(**f,**e,line_id=l['id'],account=l['account'],tag=tag,name=clean(d.get('name',''),150),category=clean(d.get('category',''),80),cost=cost,residual=res,months=months,in_service=service,method='straight_line_full_month',no_tax_or_withholding=True)
    asset_id=d.get('asset_id');a=require_asset(c,asset_id);deps=asset_events(c,asset_id,'depreciate');acc=sum(x['facts']['amount'] for x in deps)
    if kind=='depreciate':
        m=month_index(dt[:7]);first=first_month(a['in_service']);expected=first+len(deps)
        if dt!=month_date(dt[:7],31).isoformat() or m!=expected or m>=first+a['months']:raise Invalid('Post one successive completed depreciation month; no gaps or duplicates.')
        amount=target(a,m)-acc
        if amount<=0:raise Invalid('No positive depreciation due.')
        return dict(**f,asset_id=asset_id,amount=amount,accumulated_before=acc)
    if dt<a['in_service'] or any(x['date']>=dt[:7]+'-01' for x in deps) or acc!=target(a,month_index(dt[:7])-1):raise Invalid('Dispose after service begins, with all previous full months posted and no disposal-month depreciation.')
    if d.get('no_tax_or_withholding') is not True:raise Invalid('Only reviewed disposals without GST/TDS accounting implications are supported.')
    e=document(c,d.get('document_id'),'asset_disposal');proceeds=money(d.get('proceeds'));line_id=d.get('line_id') or None;code=None
    if proceeds:
        l=available_line(c,line_id)
        if l['date']!=dt or l['net']!=proceeds:raise Invalid('Sale proceeds require an exact same-day unmatched bank credit.')
        code=l['account']
    elif line_id:raise Invalid('Zero-proceeds disposal must not consume a bank line.')
    if any(x['facts']['document_sha']==e['document_sha'] for x in approved(c,'dispose')):raise Invalid('Disposal evidence already used.')
    return dict(**f,**e,asset_id=asset_id,account=code,line_id=line_id,proceeds=proceeds,cost=a['cost'],accumulated=acc,book_value=a['cost']-acc,no_tax_or_withholding=True)

def payload(kind,f):
    # Rehydrate only validated facts; monetary inputs at the API edge are rupees.
    p=dict(f)
    for k in ('cost','residual','proceeds'):
        if k in p:p[k]=f'{p[k]//100}.{p[k]%100:02d}'
    return p

def post(c,r,actor):
    f=r['facts'];kind=r['kind'];dt=r['date'];key='r13:'+r['id'];lines=[];used=[];flow='operating';source='treasury_'+kind
    if kind=='transfer':
        lines=[books.line(f['to_account'],f['amount']),books.line(f['from_account'],credit=f['amount'])];used=[available_line(c,f['debit_line_id']),available_line(c,f['credit_line_id'])];flow='transfer'
    elif kind=='match':
        n=f['net'];lines=[books.line(f['account'],max(n,0),max(-n,0)),books.line('1120',max(-n,0),max(n,0))];used=[available_line(c,f['line_id'])];source='bank_match';flow=by_id(c,'journal',f['journal_id'])['flow']
    elif kind=='acquire':
        lines=[books.line('1500',f['cost']),books.line(f['account'],credit=f['cost'])];used=[available_line(c,f['line_id'])];flow='investing'
    elif kind=='depreciate':lines=[books.line('5400',f['amount']),books.line('1590',credit=f['amount'])]
    else:
        gain=f['proceeds']-f['book_value'];lines=[books.line('1590',f['accumulated']),books.line('1500',credit=f['cost']),books.line('4210',credit=max(gain,0)),books.line('5410',max(-gain,0))]
        if f['proceeds']:lines.append(books.line(f['account'],f['proceeds']));used=[available_line(c,f['line_id'])]
        flow='investing'
    j=books.post(c,source,key,dt,lines,actor,f['reason'],flow)
    if kind=='match':add(c,'bank_match',dict(journal_id=f['journal_id'],posting_id=j['id'],bank_reference=used[0]['reference'],statement_id=used[0]['id'],account=f['account']),f['journal_id'])
    for l in used:matched(c,l,j,f.get('journal_id'))
    return j

def summary(c,start,end,tb=None):
    if tb is None:tb={r['account']:r['closing'] for r in books.statements(c,start,end)['trial_balance']}
    rows=[];cost=acc=period_dep=0;missing=0
    for a in approved(c,'acquire',end):
        f=a['facts'];deps=asset_events(c,a['id'],'depreciate',end);dis=asset_events(c,a['id'],'dispose',end);ad=sum(x['facts']['amount'] for x in deps);period_dep+=sum(x['facts']['amount'] for x in deps if x['date']>=start)
        if not dis:
            cost+=f['cost'];acc+=ad;due=max(0,target(f,last_closed_month(end))-ad);missing+=due
        else:due=0
        rows.append(dict(id=a['id'],tag=f['tag'],name=f['name'],category=f['category'],date=a['date'],in_service=f['in_service'],cost=f['cost'],residual=f['residual'],months=f['months'],accumulated=ad,book_value=0 if dis else f['cost']-ad,unposted_depreciation=due,status='disposed' if dis else 'active',next_month=None if dis or len(deps)>=f['months'] else month_key(first_month(f['in_service'])+len(deps))))
    bank_rows=[];journals={j['id']:j for j in all_of(c,'journal')}
    lines=all_of(c,'treasury_line');profiles=[account(c,PRIMARY)]+all_of(c,'treasury_account')
    for p in profiles:
        code=p['account'];ll=[l for l in (all_of(c,'bank_line') if code==PRIMARY else lines) if l.get('account',PRIMARY)==code and l['date']<=end];unmatched=sum(1 for l in ll if l['status']!='matched' or journals.get(l.get('posting_id'),{}).get('date','9999')>end)
        bank_rows.append(dict(account=code,label=p['label'],book_balance=tb[code],imported_lines=len(ll),unmatched_lines=unmatched))
    pending=[r for r in all_of(c,REVIEW) if r['status']=='pending' and r['date']<=end];unmapped_slots=[code for code in BANK_SLOTS if tb[code] and not by_ref(c,'treasury_account',code)]
    return dict(assets=rows,asset_cost=cost,accumulated=acc,net_book_value=cost-acc,period_depreciation=period_dep,unposted_depreciation=missing,asset_controls=dict(cost=dict(book=tb['1500'],subledger=cost,reconciled=tb['1500']==cost),accumulated=dict(book=-tb['1590'],subledger=acc,reconciled=-tb['1590']==acc)),banks=bank_rows,pending_count=len(pending),unmapped_slots=unmapped_slots,qualification='Management books; bank balances are GL balances, not certified statement closing balances.')

def blockers(s):
    out=[]
    if any(not x['reconciled'] for x in s['asset_controls'].values()):out.append('Fixed asset cost or accumulated depreciation differs from reviewed register.')
    if s['unposted_depreciation']:out.append('Completed asset depreciation months remain unposted.')
    if s['pending_count']:out.append('Asset or treasury review remains pending at cutoff.')
    if any(x['unmatched_lines'] for x in s['banks'] if x['account']!=PRIMARY):out.append('Additional bank statement lines remain unmatched at cutoff.')
    if s['unmapped_slots']:out.append('Additional bank balance has no reviewed account mapping.')
    return out

def install(a):
    def actor(r):
        s=a.get_actor(r)
        if s['role'] not in ('owner','administrator'):raise HTTPException(403,'Named administrator required.')
        return s['email']
    def now():return a.today().isoformat()
    @a.app.get('/api/treasury')
    def treasury_state(r:Request):
        actor(r)
        with tx() as c:
            lines=[{**x,'account':x.get('account',PRIMARY)} for x in all_of(c,'bank_line')]+all_of(c,'treasury_line');return dict(summary=summary(c,now()[:7]+'-01',now()),accounts=[account(c,PRIMARY)]+all_of(c,'treasury_account'),slots=[x for x in BANK_SLOTS if not by_ref(c,'treasury_account',x)],lines=lines,reviews=all_of(c,REVIEW),clearing=[dict(id=j['id'],net=reconciliation.bank_net(j),date=j['date'],memo=j['memo']) for j in all_of(c,'journal') if j['source']!='bank_match' and reconciliation.bank_net(j) and not by_ref(c,'bank_match',j['id'])])
    @a.app.post('/api/treasury/accounts')
    def map_account(r:Request,d:dict):
        who=actor(r);statutory.confirm(d);code=d.get('account');alias=clean(d.get('alias',''),80).casefold();label=clean(d.get('label',''),120);evidence=clean(d.get('evidence',''),500)
        with tx() as c:
            if code not in BANK_SLOTS or by_ref(c,'treasury_account',code) or alias=='primary' or any(x['alias']==alias for x in all_of(c,'treasury_account')):raise Invalid('Choose an unused additional bank slot and unique masked alias.')
            p=add(c,'treasury_account',dict(account=code,label=label,alias=alias,evidence=evidence,currency='INR',mapped_by=who,mapped_date=now()),code);audit(c,who,'treasury.account.map',p['id']);return p
    @a.app.post('/api/treasury/import')
    def import_lines(r:Request,d:dict):
        who=actor(r);statutory.confirm(d);code=d.get('account');raw=clean(d.get('csv',''),300000);source=clean(d.get('source',''),300);sha=hashlib.sha256(raw.encode()).hexdigest()
        if code not in BANK_SLOTS:raise Invalid('Use existing primary bank importer for primary account.')
        lines=[];seen=set()
        try:
            reader=csv.DictReader(io.StringIO(raw),strict=True)
            if reader.fieldnames!=['date','reference','credit','debit','description']:raise Invalid('CSV header must be date,reference,credit,debit,description.')
            for x in reader:
                if len(lines)>=2000 or None in x or any(v is None for v in x.values()):raise Invalid('Invalid CSV row or over 2,000 lines.')
                dt=statutory.actual(x['date'],now());ref=clean(x['reference'],150);cr=money(x['credit']);dr=money(x['debit']);key=ref.casefold()
                if (cr>0)==(dr>0) or key in seen:raise Invalid('Unique reference and exactly one positive amount required.')
                seen.add(key);lines.append(dict(date=dt,reference=ref,net=cr-dr,description=clean(x['description'],500,False)))
        except csv.Error:raise Invalid('Invalid CSV format.')
        if not lines:raise Invalid('No transactions in CSV.')
        with tx() as c:
            account(c,code);key=code+':'+sha;prior=by_ref(c,'treasury_import',key)
            if prior:return prior
            batch=add(c,'treasury_import',dict(account=code,sha=sha,source=source,created_date=now(),new_count=0,line_count=len(lines)),key)
            for l in lines:
                key=code+':'+l['reference'].casefold();prior=by_ref(c,'treasury_line',key)
                if prior:
                    if any(prior[k]!=v for k,v in l.items()):raise Invalid('Conflicting bank reference within selected account.')
                    continue
                ensure_open(c,l['date']);add(c,'treasury_line',dict(**l,account=code,batch_id=batch['id'],status='unmatched',posting_id=None),key);batch['new_count']+=1
            save(c,'treasury_import',batch);audit(c,who,'treasury.import',batch['id']);return batch
    @a.app.post('/api/treasury/reviews')
    def prepare(r:Request,d:dict):
        who=actor(r);statutory.confirm(d);kind=d.get('kind')
        with tx() as c:
            f=facts(c,kind,d,now());ids={f[k] for k in ('line_id','credit_line_id','debit_line_id','journal_id','asset_id','document_id') if f.get(k)}
            for p in all_of(c,REVIEW):
                if p['status']=='pending' and (ids & {p['facts'][k] for k in ('line_id','credit_line_id','debit_line_id','journal_id','asset_id','document_id') if p['facts'].get(k)} or kind=='acquire' and p['kind']=='acquire' and p['facts']['tag']==f['tag']):raise Invalid('Overlapping pending review; resolve it first.')
            row=add(c,REVIEW,dict(kind=kind,date=f['date'],facts=f,status='pending',prepared_by=who));audit(c,who,'treasury.review.prepare',row['id']);return row
    @a.app.post('/api/treasury/reviews/{id}/decision')
    def decision(r:Request,id:str,d:dict):
        who=actor(r);statutory.confirm(d)
        with tx() as c:
            row=a.must(c,REVIEW,id)
            if row['status']!='pending':raise Invalid('Only pending reviews may be decided.')
            if row['prepared_by']==who:raise HTTPException(403,'Independent reviewer required.')
            if d.get('decision')=='approve':
                if facts(c,row['kind'],payload(row['kind'],row['facts']),now())!=row['facts']:raise Invalid('Source changed; reject and prepare again.')
                j=post(c,row,who);row['posting_id']=j['id']
            return statutory.decide(c,row,d,who,REVIEW)
