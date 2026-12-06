"""R18 versioned, read-only entity statement interchange and gross group aggregation.
No personal records, tokens, document bytes, payment instructions or invented FX rates.
A checksum detects corruption; it is not authentication or external audit evidence.
"""
import json,re
from fastapi import Request
from engine import Invalid,month_date
from store import tx,INSTANCE,audit
from chart import CHART
import books,fpna,controls
SCHEMA='eunifi.finance.statement.v1'

def build(c,month):
    start=month_date(month,1).isoformat();end=month_date(month,31).isoformat();d=books.statements(c,start,end)
    content=dict(schema=SCHEMA,organisation_id=INSTANCE.organisation_id,entity_id=INSTANCE.entity_id,instance_id=INSTANCE.instance_id,currency='INR',period=month,as_of=end,source_sha=fpna.ledger_sha(c,end),trial_balance=[{k:r[k] for k in ('account','name','type','opening','debits','credits','closing')} for r in d['trial_balance']],cash_flow=d['cash_flow'],qualification='Provisional management book export; not a statutory filing, signed attestation or audit.')
    return {'content':content,'sha256':fpna.sha(content)}

def validate(bundle):
    if not isinstance(bundle,dict) or not isinstance(bundle.get('content'),dict) or fpna.sha(bundle['content'])!=bundle.get('sha256'):raise Invalid('Statement checksum invalid.')
    d=bundle['content'];rows=d.get('trial_balance');month_date(d.get('period'),1)
    if d.get('schema')!=SCHEMA or d.get('currency')!='INR' or d.get('as_of')!=month_date(d['period'],31).isoformat() or not isinstance(rows,list) or len(rows)!=len(CHART):raise Invalid('Unsupported schema, currency or reporting cutoff.')
    for key in ('organisation_id','entity_id','instance_id','source_sha'):
        if not isinstance(d.get(key),str) or not d[key] or len(d[key])>128:raise Invalid('Missing entity/source identifier.')
    if not re.fullmatch('[a-f0-9]{64}',d['source_sha']):raise Invalid('Invalid source hash.')
    codes=set()
    for r in rows:
        if not isinstance(r,dict):raise Invalid('Invalid trial balance row.')
        k=r.get('account')
        if not isinstance(k,str) or k not in CHART or k in codes or r.get('type')!=CHART[k][1]:raise Invalid('Chart mismatch.')
        codes.add(k)
        for field in ('opening','debits','credits','closing'):
            if type(r.get(field))!=int or abs(r[field])>2**53-1:raise Invalid('Monetary fields must be bounded integer minor units.')
        if r['debits']<0 or r['credits']<0 or r['closing']!=r['opening']+r['debits']-r['credits']:raise Invalid('Trial balance row does not bridge.')
    if sum(r['opening'] for r in rows) or sum(r['closing'] for r in rows) or sum(r['debits']-r['credits'] for r in rows):raise Invalid('Trial balance does not reconcile.')
    f=d.get('cash_flow')
    if not isinstance(f,dict) or any(type(f.get(k))!=int or abs(f[k])>2**53-1 for k in ('opening','operating','investing','financing','closing','unmapped')):raise Invalid('Invalid cash flow.')
    if f['opening']+f['operating']+f['investing']+f['financing']!=f['closing'] or f['opening']!=sum(r['opening'] for r in rows if CHART[r['account']][2]=='cash') or f['closing']!=sum(r['closing'] for r in rows if CHART[r['account']][2]=='cash') or f['unmapped']!=next(r['closing'] for r in rows if r['account']=='1120'):raise Invalid('Cash flow does not reconcile to ledger.')
    return d

def aggregate(bundles):
    if not isinstance(bundles,list) or not 2<=len(bundles)<=25:raise Invalid('Provide 2–25 compatible statement exports.')
    ds=[validate(x) for x in bundles];first=ds[0];ids=[x['entity_id'] for x in ds]
    if len(set(ids))!=len(ds) or len(set(x['instance_id'] for x in ds))!=len(ds) or any(x['organisation_id']!=first['organisation_id'] or x['period']!=first['period'] for x in ds):raise Invalid('Require unique entities in the same organisation and reporting period.')
    by={r['account']:{'account':r['account'],'name':CHART[r['account']][0],'type':r['type'],**{k:0 for k in ('opening','debits','credits','closing')}} for r in first['trial_balance']}
    for d in ds:
        for r in d['trial_balance']:
            for k in ('opening','debits','credits','closing'):by[r['account']][k]+=r[k]
    rows=list(by.values());
    if any(abs(r[k])>2**53-1 for r in rows for k in ('opening','debits','credits','closing')):raise Invalid('Group exceeds exact JavaScript minor-unit interchange range.')
    income=-sum(r['debits']-r['credits'] for r in rows if r['type']=='income');expense=sum(r['debits']-r['credits'] for r in rows if r['type']=='expense');assets=sum(r['closing'] for r in rows if r['type']=='asset');liabilities=-sum(r['closing'] for r in rows if r['type']=='liability');equity=-sum(r['closing'] for r in rows if r['type'] in ('equity','income','expense'));cash={k:sum(x['cash_flow'][k] for x in ds) for k in ('opening','operating','investing','financing','closing','unmapped')}
    if any(abs(n)>2**53-1 for n in [income,expense,income-expense,assets,liabilities,equity,*cash.values()]):raise Invalid('Group totals exceed exact interchange range.')
    return dict(schema='eunifi.finance.gross_group.v1',organisation_id=first['organisation_id'],period=first['period'],currency='INR',entities=ids,source_checksums=[x['sha256'] for x in bundles],trial_balance=rows,pnl=dict(income=income,expenses=expense,profit=income-expense),balance_sheet=dict(assets=assets,liabilities=liabilities,equity=equity,balanced=assets==liabilities+equity),cash_flow=cash,qualification='Gross aggregation only; checksums are not source authentication. No intercompany eliminations, FX, minority interests, ownership adjustments or consolidation certification.')

def install(a):
    @a.app.get('/api/exchange/statement')
    def export(r:Request,month:str):
        s=a.get_actor(r)
        if month_date(month,31)>=a.today():raise Invalid('Completed reporting month required.')
        with tx() as c:
            row=build(c,month);validate(row);return row
    @a.app.post('/api/exchange/aggregate')
    def group(r:Request,d:dict):
        a.get_actor(r);controls.confirm(d);return aggregate(d.get('bundles'))
