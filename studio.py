"""R08 recovery: deterministic, versioned, restricted cross-domain automation.
No financial mutations or external requests are executed by these rules.
All rules are disabled until explicitly approved. All amounts are integer paise.
"""
import os, hashlib, json, calendar
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import Request
from engine import Invalid, clean, bounds_int, money
from store import tx, all_of, by_ref, by_id, add, audit
import books, reconciliation

# User-selectable only where the underlying domain supports optional input.
FIELDS={
    'client': {'address':'Billing address','gstin':'GST registration','place_of_supply':'Place of supply','sac':'Service accounting code'},
    'project': {'description':'Scope description','member_ids':'Assigned members','client_id':'Customer link'},
    'task': {'description':'Task description','employee_id':'Assignee','estimate_minutes':'Estimated minutes (positive)'},
    'timesheet': {'task_id':'Task link'},
}
# Conditional requirement predicates are limited to real source fields available
# in both the live validation and supported historical import paths.
CONDITIONAL_CONTEXT={
    'client': {'gst_rate':('positive',), 'frequency':('equals',)},
    'project': {'client_id':('present','absent'), 'status':('equals',)},
    'task': {'priority':('equals',), 'parent_id':('present','absent')},
    'timesheet': {'assignment_id':('present','absent'), 'task_id':('present','absent')},
}
CONDITIONAL_ENUMS={('client','frequency'):{'once','recurring','milestone','advanced'},('project','status'):{'planned','active','on_hold','cancelled','completed'},('task','priority'):{'low','normal','high','urgent'}}

def conditional_rules(key,items):
    if not isinstance(items,list) or len(items)>20:raise Invalid('Use up to 20 conditional requirements.')
    out=[]
    for x in items:
        if not isinstance(x,dict):raise Invalid('Invalid conditional requirement.')
        f,o,req=x.get('field'),x.get('op'),x.get('require')
        if not isinstance(f,str) or f not in CONDITIONAL_CONTEXT[key] or o not in CONDITIONAL_CONTEXT[key][f] or not isinstance(req,list) or not req or any(not isinstance(k,str) or k not in FIELDS[key] or k==f for k in req) or len(set(req))!=len(req):raise Invalid('Invalid conditional source or required fields.')
        v=x.get('value') if o=='equals' else None
        if o=='equals' and (not isinstance(v,str) or v not in CONDITIONAL_ENUMS[(key,f)]):raise Invalid('Choose a supported condition value.')
        row=dict(field=f,op=o,value=v,require=sorted(req))
        if row in out:raise Invalid('Duplicate conditional requirement.')
        out.append(row)
    return out

def condition_matches(key,x,d):
    defaults={'frequency':None,'status':'planned','priority':'normal'}
    v=d.get(x['field'],defaults.get(x['field']));o=x['op']
    if o=='positive':return money(v if v not in (None,'') else '0')>0
    if o=='equals':return v==x['value']
    present=isinstance(v,str) and bool(v.strip())
    return present if o=='present' else not present

# No mandatory accounting, evidence, security, or tax gates can be disabled.
CATALOG={
    'collection_due': ('Upcoming collections', 'Days before due date', 3, True),
    'collection_overdue': ('Overdue collections', 'Days overdue', 7, True),
    'renewal': ('Contract expiry review', 'Days before expiry', 30, False),
    'task_due': ('Upcoming task deadline', 'Days before deadline', 2, False),
    'task_overdue': ('Overdue task', 'Days overdue', 1, False),
    'payroll_review': ('Payroll preparation', 'Days before month end', 3, False),
    'bank_unmatched': ('Unmatched bank statement line', 'Days since transaction', 1, True),
    'tax_evidence': ('GST / TDS evidence review', 'Days since invoice', 7, True),
    'liquidity': ('Forecast reserve shortfall', 'Maximum forecast age (days)', 14, True),
    'cfo_monthly': ('Monthly CFO snapshot', 'Day of following month', 1, False),
    'cfo_board': ('Monthly CEO / Board pack', 'Day of following month', 1, False),
}

def clock(): return datetime.now(timezone.utc)
def local(now): return now.astimezone(ZoneInfo(os.getenv('TZ_NAME','Asia/Kolkata')))
def confirmed(d):
    if d.get('confirm') is not True: raise Invalid('Explicit approval required.')
def strict_bool(d,k,default=False):
    x=d.get(k,default)
    if type(x) is not bool: raise Invalid('Boolean required: '+k)
    return x

def latest(c,kind,key):
    return max((r for r in all_of(c,kind) if r['key']==key),key=lambda r:r['version'],default=None)

def set_fields(c,d,actor):
    confirmed(d);key=d.get('form')
    if key not in FIELDS: raise Invalid('Unsupported form.')
    fields=d.get('required_fields')
    if not isinstance(fields,list) or any(not isinstance(f,str) or f not in FIELDS[key] for f in fields) or len(set(fields))!=len(fields): raise Invalid('Select only supported optional fields. Core validation cannot be disabled.')
    reason=clean(d.get('reason',''),600);prev=latest(c,'studio_fields',key);v=prev['version']+1 if prev else 1
    if d.get('expected_version')!=(v-1): raise Invalid('Configuration changed; reload before editing.')
    conditions=conditional_rules(key,d.get('conditional_requirements',prev.get('conditional_requirements',[]) if prev else []))
    r=add(c,'studio_fields',dict(key=key,version=v,required_fields=sorted(fields),conditional_requirements=conditions,reason=reason,actor=actor,created_at=clock().isoformat()),key+':'+str(v));audit(c,actor,'studio.fields.version',r['id']);return r

def enforce(c,key,d):
    r=latest(c,'studio_fields',key)
    if not r:return
    required=set(r['required_fields'])
    for x in r.get('conditional_requirements',[]):
        if condition_matches(key,x,d):required.update(x['require'])
    for f in sorted(required):
        value=d.get(f)
        if f=='estimate_minutes':
            present=not isinstance(value,bool) and str(value).isdigit() and int(value)>0
        elif f=='member_ids':present=isinstance(value,list) and bool(value)
        else:present=isinstance(value,str) and bool(value.strip())
        if not present:raise Invalid('Required by approved '+key+' field policy: '+FIELDS[key][f])

def configure(c,key,d,actor):
    confirmed(d)
    if key not in CATALOG: raise Invalid('Unknown rule template.')
    prev=latest(c,'studio_rule',key);v=prev['version']+1 if prev else 1
    if d.get('expected_version')!=v-1: raise Invalid('Rule version changed; reload before editing.')
    low,high=(1,28) if key in ('cfo_monthly','cfo_board') else (0,365)
    threshold=bounds_int(d.get('threshold',CATALOG[key][2]),low,high)
    minimum=money(d.get('minimum_amount','0')) if CATALOG[key][3] else 0
    r=add(c,'studio_rule',dict(key=key,version=v,enabled=strict_bool(d,'enabled'),email_enabled=strict_bool(d,'email_enabled'),threshold=threshold,minimum=minimum,run_minute=bounds_int(d.get('run_minute',540),0,1439),reason=clean(d.get('reason',''),600),created_at=clock().isoformat(),actor=actor),key+':'+str(v));audit(c,actor,'studio.rule.version',r['id']);return r

def evaluate(c,rule,now):
    """Read-only. Evidence is local verified book/work state, not a prediction model."""
    key=rule['key'];day=local(now).date();ds=day.isoformat();n=rule['threshold'];minimum=rule['minimum'];matches=[]
    def emit(target,label,detail,amount=None):
        if amount is not None and amount<minimum:return
        matches.append(dict(target=str(target),label=str(label),detail=str(detail),amount=amount))
    def delta(s):return (day-datetime.fromisoformat(s).date()).days
    if key.startswith('collection_'):
        clients={x['id']:x for x in all_of(c,'client')}
        for x in all_of(c,'invoice'):
            cl=clients.get(x['client_id'],{})
            if x['status']!='issued' or x.get('expected_balance',0)<=0 or x.get('deferred') or cl.get('migration_hold'):continue
            days=delta(x['due_date'])
            if (key=='collection_due' and -n<=days<=0) or (key=='collection_overdue' and days>0 and days>=n):emit(x['id'],x['ref'],'Expected cash outstanding; due '+x['due_date'],x['expected_balance'])
    elif key=='renewal':
        for x in all_of(c,'client'):
            if x['status']=='active' and not x.get('migration_hold') and 0<=-delta(x['end'])<=n:emit(x['id']+':'+x['contract_id'],x['name'],'Contract ends '+x['end']+'; review terms before renewal.')
    elif key.startswith('task_'):
        ps={p['id']:p for p in all_of(c,'project')}
        for x in all_of(c,'task'):
            if x['status'] in ('done','cancelled','review') or ps.get(x['project_id'],{}).get('status')!='active':continue
            days=delta(x['due'])
            if (key=='task_due' and -n<=days<=0) or (key=='task_overdue' and days>0 and days>=n):emit(x['id'],x['title'],'Due '+x['due']+' / '+x['status'])
    elif key=='payroll_review':
        period=ds[:7];end=day.replace(day=calendar.monthrange(day.year,day.month)[1]);remaining=(end-day).days
        if remaining<=n:
            for x in all_of(c,'employee'):
                if x['status']=='active' and x['start']<=ds and not by_ref(c,'payroll',x['id']+':'+period):emit(x['id']+':'+period,x['name'],'Prepare payroll for '+period+'; no compensation changed.')
    elif key=='bank_unmatched':
        for x in all_of(c,'bank_line'):
            if x['status']=='unmatched' and delta(x['date'])>=n:emit(x['id'],x['reference'],'Unmatched imported bank transaction / '+x['date'],abs(x['net']))
    elif key=='tax_evidence':
        for x in all_of(c,'invoice'):
            if x['status']!='issued' or delta(x['issue_date'])<n:continue
            for kind,amount in [('gst',x.get('gst',0)),('tds',x.get('confirmed_tds',0))]:
                if kind=='tds' and x.get('expected_tds',0)>amount:emit(x['id']+':tds_expected',x['ref'],'Expected withholding not fully recorded; review deduction evidence.',x['expected_tds']-amount)
                if amount>0:
                    status=reconciliation.tax_summary(c,x['id'],kind,amount,ds)
                    if status!='matched_supplied_evidence':emit(x['id']+':'+kind,x['ref'],kind.upper()+' evidence: '+status+'; not government verification.',amount)
    elif key=='liquidity':
        forecasts=[x for x in all_of(c,'forecast') if 0<=delta(x['as_of'])<=n]
        f=max(forecasts,key=lambda x:x['as_of'],default=None)
        if f:
            b=books.statements(c,f['as_of'][:7]+'-01',f['as_of'])['cash_flow']
            if b['closing']!=f['opening_cash'] or b['unmapped']!=f['unmapped']:
                emit(f['id'],f['as_of'],'Forecast stale: opening cash or unmapped movements changed; refresh assumptions before decisions.')
            else:
                gap=f['scenarios']['downside']['reserve_gap']
                if gap>0:emit(f['id'],f['as_of'],'Illustrative downside under saved assumptions; reserve gap, not a prediction of cleared funds.',gap)
    elif key in ('cfo_monthly','cfo_board'):
        previous=day.replace(day=1)-timedelta(days=1)
        if day.day>=n:emit(previous.strftime('%Y-%m'),previous.strftime('%Y-%m'),('Generate a provisional 15-section board pack' if key=='cfo_board' else 'Generate a provisional CFO snapshot')+' from the completed month; no board approval or financial data distribution.')
    return matches

def ready(rule,now):
    t=local(now);return rule['enabled'] and t.hour*60+t.minute>=rule['run_minute']

def save_snapshot(c,a,month,actor):
    # Reuse the real CFO path without acquiring a nested database transaction.
    data=a.compute_cfo(month,connection=c)
    sha=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    row=by_ref(c,'cfo_snapshot',sha)
    if not row:
        row=add(c,'cfo_snapshot',dict(month=month,created_at=clock().isoformat(),created_by=actor,sha=sha,data=data,status='provisional'),sha);audit(c,actor,'cfo.snapshot',row['id'])
    return row['id']

def run(c,a,now=None,actor='studio.scheduler'):
    now=now or clock();ds=local(now).date().isoformat();result={'created':0,'skipped':0,'failed':0,'reports':0}
    for key in CATALOG:
        r=latest(c,'studio_rule',key)
        if not r or not ready(r,now):continue
        # Savepoint per rule isolates failures, preserves atomicity of its own actions.
        try:
            counts={'created':0,'skipped':0,'reports':0}
            with c.begin_nested():
                matches=evaluate(c,r,now)
                # One daily digest per rule, one snapshot per completed reporting month.
                if not matches:continue
                bucket=matches[0]['target'] if key in ('cfo_monthly','cfo_board') else ds
                ref=key+':'+bucket
                if by_ref(c,'studio_execution',ref):result['skipped']+=1;continue
                snapshot=save_snapshot(c,a,bucket,actor) if key=='cfo_monthly' else None
                board_id=None
                if key=='cfo_board':
                    import board_pack
                    board_id=board_pack.create(c,a,bucket,actor)['id']
                e=add(c,'studio_execution',dict(key=key,rule_id=r['id'],version=r['version'],bucket=bucket,at=now.isoformat(),status='board_pack_ready' if board_id else ('snapshot_ready' if snapshot else 'review_ready'),matches=matches,snapshot_id=snapshot,board_pack_id=board_id,actor=actor),ref)
                if r['email_enabled'] and (addr:=os.getenv('ALERT_EMAIL',a.ADMIN)):
                    # No customer, employee, or unrestricted data is emailed by these templates.
                    a.queue(c,'studio:'+e['id'],addr,'Hue Cycle / '+CATALOG[key][0],f"{len(matches)} item(s) require review. Sign in to the private Automation Studio. No payment, filing or approval has been executed.")
                audit(c,actor,'studio.execute',e['id']);counts['created']=1;counts['reports']=int(bool(snapshot or board_id))
            for k,v in counts.items():result[k]+=v
        except Exception as ex:
            # No secret values, raw payloads or exception contents in execution history.
            failref=key+':'+ds+':'+str(r['version'])
            if not by_ref(c,'studio_failure',failref):
                f=add(c,'studio_failure',dict(key=key,rule_id=r['id'],date=ds,error_type=type(ex).__name__,at=now.isoformat()),failref);audit(c,actor,'studio.failed',f['id'])
            result['failed']+=1
    return result

def allow_queued_mail(c,row,a,now=None):
    if not row['ref'].startswith('studio:'):return True
    if os.getenv('STUDIO_AUTOMATION_ENABLED')!='1':return False
    now=now or clock();e=by_id(c,'studio_execution',row['ref'][7:])
    if not e or row['to']!=os.getenv('ALERT_EMAIL',a.ADMIN):return False
    r=latest(c,'studio_rule',e['key'])
    if not r or r['id']!=e['rule_id'] or not ready(r,now) or not r['email_enabled']:return False
    if e['key'] in ('cfo_monthly','cfo_board'):
        previous=local(now).date().replace(day=1)-timedelta(days=1)
        kind,ident=('cfo_board_pack',e.get('board_pack_id')) if e['key']=='cfo_board' else ('cfo_snapshot',e['snapshot_id'])
        return e['bucket']==previous.strftime('%Y-%m') and bool(ident and by_id(c,kind,ident))
    # A stale digest is suppressed if even one original target has resolved or its data changed.
    if e['bucket']!=local(now).date().isoformat():return False
    try:return e['matches']==evaluate(c,r,now)
    except Exception:return False

def install(a):
    app=a.app
    @app.get('/api/studio')
    def state(r:Request):
        a.get_actor(r)
        with tx() as c:
            return {'catalog':{k:dict(title=v[0],threshold_label=v[1],default=v[2],amount_filter=v[3]) for k,v in CATALOG.items()},'fields':FIELDS,'rules':[v for k in CATALOG if (v:=latest(c,'studio_rule',k))],'field_policies':[v for k in FIELDS if (v:=latest(c,'studio_fields',k))],'history':all_of(c,'studio_execution')[-100:][::-1],'failures':all_of(c,'studio_failure')[-100:][::-1],'rule_versions':all_of(c,'studio_rule')[-100:][::-1],'field_versions':all_of(c,'studio_fields')[-100:][::-1],'scheduler_enabled':os.getenv('SCHEDULER_ENABLED')=='1','studio_enabled':os.getenv('STUDIO_AUTOMATION_ENABLED')=='1','email_enabled':os.getenv('AUTOMATION_ENABLED')=='1'}
    @app.post('/api/studio/rules/{key}')
    def edit_rule(r:Request,key:str,d:dict):
        actor=a.get_actor(r)['email']
        with tx() as c:return configure(c,key,d,actor)
    @app.post('/api/studio/fields')
    def edit_fields(r:Request,d:dict):
        actor=a.get_actor(r)['email']
        with tx() as c:return set_fields(c,d,actor)
    @app.get('/api/studio/preview/{key}')
    def preview(r:Request,key:str):
        a.get_actor(r)
        if key not in CATALOG:raise Invalid('Unknown rule template.')
        with tx() as c:
            rule=latest(c,'studio_rule',key)
            if not rule:rule=dict(key=key,threshold=CATALOG[key][2],minimum=0,enabled=False,run_minute=540,version=0)
            return {'rule':rule,'due':ready(rule,clock()),'matches':evaluate(c,rule,clock()),'read_only':True}
    @app.post('/api/studio/run')
    def manual_run(r:Request,d:dict):
        actor=a.get_actor(r)['email'];confirmed(d)
        with tx() as c:return run(c,a,actor=actor)
