"""R20 / Exact management allocation of every posted P&L line.
The statutory journal remains the source of truth; time-cost estimates are never
added as expenses. An independently reviewed allocation is tied to the ledger
snapshot and cannot be reused after a change. INR, paise, dedicated entity.
"""
from collections import defaultdict
from fastapi import Request,HTTPException
from engine import Invalid,clean,month_date,money
from store import tx,all_of,by_id,add,save,audit
from chart import CHART
import fpna,controls

KIND='profit_allocation'
CORPORATE='corporate'

def basis(c,month):
    start,end=month_date(month,1).isoformat(),month_date(month,31).isoformat()
    clients={x['id']:x for x in all_of(c,'client')}
    lines=[]
    for j in all_of(c,'journal'):
        if not start<=j['date']<=end or j['source']=='migration_opening':continue
        for i,l in enumerate(j['lines']):
            acct=l['account'];typ=CHART[acct][1]
            if typ not in ('income','expense'):continue
            amount=(l['credit']-l['debit']) if typ=='income' else (l['debit']-l['credit'])
            # Service revenue already tied to a client cannot be attributed elsewhere.
            # An unlinked service revenue entry can be assigned only by independent review.
            if acct=='4100' and l.get('party') and l['party'] not in clients:
                raise Invalid('Posted service revenue references an unknown client; reconcile before allocation.')
            fixed=l.get('party') if acct=='4100' and l.get('party') else None
            lines.append(dict(key=j['id']+':'+str(i),journal_id=j['id'],journal_ref=j['ref'],date=j['date'],account=acct,account_name=CHART[acct][0],type=typ,amount=amount,fixed_client=fixed,memo=j['memo']))
    return dict(month=month,start=start,end=end,ledger_sha=fpna.ledger_sha(c,end),lines=lines)

def parse(c,b,raw):
    if not isinstance(raw,list) or len(raw)>10000 or any(not isinstance(x,dict) for x in raw):raise Invalid('Provide bounded line allocations.')
    clients={x['id']:x for x in all_of(c,'client')};projects={x['id']:x for x in all_of(c,'project')}
    lookup={x['key']:x for x in b['lines']};seen=set();out=[]
    for row in raw:
        key=row.get('key');parts=row.get('parts')
        if not isinstance(key,str) or key not in lookup or key in seen:raise Invalid('Unknown or duplicate source line.')
        seen.add(key);line=lookup[key]
        if not isinstance(parts,list) or not 1<=len(parts)<=100:raise Invalid('Each source line requires 1–100 reviewed allocations.')
        allocations=[];targets=set();total=0
        for p in parts:
            if not isinstance(p,dict):raise Invalid('Invalid allocation part.')
            client=p.get('client_id');project=p.get('project_id') or None
            if not isinstance(client,str) or (client!=CORPORATE and client not in clients):raise Invalid('Unknown allocation destination.')
            if project is not None and (not isinstance(project,str) or project not in projects or projects[project].get('client_id')!= (None if client==CORPORATE else client)):
                raise Invalid('Project must belong to the selected client or corporate scope.')
            if line['fixed_client'] and client!=line['fixed_client']:raise Invalid('Existing customer revenue attribution cannot be reassigned.')
            if (client,project) in targets:raise Invalid('Duplicate destination on source line.')
            targets.add((client,project));amount=money(p.get('amount'))
            if not amount:raise Invalid('Allocation amounts must be positive.')
            total+=amount
            allocations.append(dict(client_id=client,project_id=project,amount=amount if line['amount']>0 else -amount))
        if total!=abs(line['amount']):raise Invalid('Allocation must equal the exact posted amount for '+line['journal_ref']+'.')
        out.append(dict(key=key,parts=sorted(allocations,key=lambda x:(x['client_id'],x['project_id'] or ''))))
    if seen!=set(lookup):raise Invalid('Every posted income and expense line needs an explicit allocation.')
    return sorted(out,key=lambda x:x['key'])

def summary(b,allocations):
    lookup={x['key']:x for x in b['lines']};groups={}
    for row in allocations:
        line=lookup[row['key']]
        for p in row['parts']:
            k=(p['client_id'],p['project_id']);g=groups.setdefault(k,dict(client_id=k[0],project_id=k[1],income=0,expense=0))
            g[line['type']]+=p['amount']
    rows=[]
    for k,v in sorted(groups.items(),key=lambda x:(x[0][0],x[0][1] or '')):rows.append({**v,'profit':v['income']-v['expense']})
    totals={k:sum(x[k] for x in rows) for k in ('income','expense','profit')}
    expected={k:sum(x['amount'] for x in b['lines'] if x['type']==k) for k in ('income','expense')};expected['profit']=expected['income']-expected['expense']
    if totals!=expected:raise Invalid('Management allocation fails the P&L bridge.')
    return dict(rows=rows,totals=totals,expected=expected,reconciled=True)

def latest_approved(c,month):return max((x for x in all_of(c,KIND) if x['month']==month and x['status']=='approved'),key=lambda x:x['version'],default=None)

def for_report(c,month):
    row=latest_approved(c,month)
    if not row:return dict(status='unallocated',allocation_id=None,reason='No independently approved full-period allocation.')
    if row['basis']['ledger_sha']!=fpna.ledger_sha(c,row['basis']['end']):return dict(status='stale',allocation_id=row['id'],reason='Ledger changed after management allocation approval; prepare a new version.')
    names={x['id']:x['name'] for x in all_of(c,'client')};projects={x['id']:x['name'] for x in all_of(c,'project')}
    groups=[{**x,'client':names.get(x['client_id'],'Corporate / unallocated to clients'),'project':projects.get(x['project_id'])} for x in row['summary']['rows']]
    return dict(status='reviewed',allocation_id=row['id'],ledger_sha=row['basis']['ledger_sha'],reviewed_by=row['reviewed_by'],basis=row['reason'],rows=groups,totals=row['summary']['totals'],reconciled=True,qualification='Reviewed allocation of all recorded P&L activity; corporate items remain explicit. Completeness of statutory books and allocation methodology require actual accounting sign-off.')

def install(a):
    @a.app.get('/api/profitability')
    def state(r:Request,month:str):
        a.get_actor(r)
        if month_date(month,31)>=a.today():raise Invalid('Use a completed month for full allocation.')
        with tx() as c:return dict(basis=basis(c,month),report=for_report(c,month),versions=[{k:v for k,v in x.items() if k not in ('basis','allocations')} for x in all_of(c,KIND) if x['month']==month],clients=[dict(id=x['id'],name=x['name']) for x in all_of(c,'client')],projects=[dict(id=x['id'],name=x['name'],client_id=x.get('client_id')) for x in all_of(c,'project')])
    @a.app.get('/api/profitability/versions/{id}')
    def inspect(r:Request,id:str):
        a.get_actor(r)
        with tx() as c:return a.must(c,KIND,id)
    @a.app.post('/api/profitability/proposals')
    def prepare(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d);month=d.get('month')
        if month_date(month,31)>=a.today():raise Invalid('Use a completed month.')
        with tx() as c:
            b=basis(c,month)
            if not b['lines']:raise Invalid('No posted P&L movements in this period.')
            if d.get('ledger_sha')!=b['ledger_sha']:raise Invalid('Ledger changed; refresh source lines.')
            if any(x['month']==month and x['status']=='pending' for x in all_of(c,KIND)):raise Invalid('Resolve the pending allocation before creating another.')
            allocations=parse(c,b,d.get('allocations'));v=max((x['version'] for x in all_of(c,KIND) if x['month']==month),default=0)+1
            row=add(c,KIND,dict(month=month,version=v,basis=b,allocations=allocations,summary=summary(b,allocations),reason=clean(d.get('reason',''),800),prepared_by=s['email'],status='pending'),month+':'+str(v));audit(c,s['email'],'profitability.prepare',row['id']);return row
    @a.app.post('/api/profitability/proposals/{id}/decision')
    def decide(r:Request,id:str,d:dict):
        s=a.get_actor(r);controls.confirm(d);decision=d.get('decision')
        if decision not in ('approve','reject'):raise Invalid('Choose approval or rejection.')
        with tx() as c:
            row=a.must(c,KIND,id)
            if row['status']!='pending':raise Invalid('Allocation already decided.')
            if row['prepared_by']==s['email']:raise HTTPException(403,'Independent allocation review required.')
            if decision=='approve':
                b=basis(c,row['month'])
                if b!=row['basis']:raise Invalid('Ledger or source changed; reject and prepare a new allocation.')
                # Revalidate association and signed amounts at approval, not only at preparation.
                raw=[{'key':x['key'],'parts':[{'client_id':p['client_id'],'project_id':p['project_id'],'amount':fpna.moneystr(abs(p['amount']))} for p in x['parts']]} for x in row['allocations']]
                if parse(c,b,raw)!=row['allocations'] or summary(b,row['allocations'])!=row['summary']:raise Invalid('Allocation evidence changed.')
            row.update(status='approved' if decision=='approve' else 'rejected',reviewed_by=s['email'],review_note=clean(d.get('note',''),600));save(c,KIND,row);audit(c,s['email'],'profitability.'+row['status'],id);return row
