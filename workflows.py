"""Governed conditional workflows over known source facts, not arbitrary code.
Independent approval activates an immutable version; internal cases only.
No email, fund movement, statutory posting or payroll mutation is authorised.
"""
from datetime import datetime,timezone,timedelta
import hashlib,json
from fastapi import Request,HTTPException
from engine import Invalid,clean,money,bounds_int,iso
from store import tx,all_of,by_id,by_ref,add,save,audit
import studio,controls,identity,fpna

TEMPLATES=tuple(k for k in studio.CATALOG if k not in ('cfo_monthly','cfo_board'))
NUMERIC={'amount','days_since_due'}
TEXT={'status','priority','rule','label','detail'}
OPS={'eq','ne','gt','ge','lt','le','contains','present','absent'}

def definitions(c):
    rows={}
    for x in all_of(c,'workflow_rule'):
        # Only approved versions become effective; a pending change does not disable an active rule.
        if x['status']=='approved' and (x['key'] not in rows or x['version']>rows[x['key']]['version']):rows[x['key']]=x
    return rows

def parse_condition(x):
    if not isinstance(x,dict):raise Invalid('Expected a condition.')
    f,o=x.get('field'),x.get('op')
    if not isinstance(f,str) or not isinstance(o,str) or f not in NUMERIC|TEXT or o not in OPS:raise Invalid('Unsupported condition field or operator.')
    if o in ('present','absent'):v=None
    elif f in NUMERIC:
        if o=='contains':raise Invalid('Text operator on numeric field.')
        if f=='amount':v=money(x.get('value'))
        else:
            raw=x.get('value')
            if type(raw) not in (int,str) or not str(raw).lstrip('-').isdigit() or not -3650<=int(raw)<=3650:raise Invalid('Days outside supported range.')
            v=int(raw)
    else:
        if o not in ('eq','ne','contains'):raise Invalid('Unsupported text operator.')
        v=clean(x.get('value',''),300).casefold()
    return dict(field=f,op=o,value=v)

def test_condition(fact,x):
    val=fact.get(x['field']);o=x['op'];v=x['value']
    if o=='present':return val is not None and val!=''
    if o=='absent':return val is None or val==''
    if val is None:return False  # unknown data is not a negative match
    if x['field'] in TEXT:val=str(val).casefold()
    if o=='eq':return val==v
    if o=='ne':return val!=v
    if o=='gt':return val>v
    if o=='ge':return val>=v
    if o=='lt':return val<v
    if o=='le':return val<=v
    if o=='contains':return v in val
    return False

def facts(c,rule,now):
    day=studio.local(now).date();key=rule['template'];out=[]
    base=dict(key=key,threshold=rule['threshold'],minimum=0)
    for match in studio.evaluate(c,base,now):
        source=None
        if key.startswith('collection_'):source=by_id(c,'invoice',match['target'])
        elif key.startswith('task_'):source=by_id(c,'task',match['target'])
        elif key=='renewal':source=by_id(c,'client',match['target'].split(':')[0])
        elif key=='bank_unmatched':source=by_id(c,'bank_line',match['target'])
        elif key=='tax_evidence':source=by_id(c,'invoice',match['target'].split(':')[0])
        elif key=='payroll_review':source=by_id(c,'employee',match['target'].split(':')[0])
        elif key=='liquidity':source=by_id(c,'forecast',match['target'])
        source=source or {};dt=source.get('due_date') or source.get('due') or (source.get('end') if key=='renewal' else None)
        fact=dict(**match,rule=key,status=source.get('status'),priority=source.get('priority'),days_since_due=(day-datetime.fromisoformat(dt).date()).days if dt else None)
        results=[test_condition(fact,x) for x in rule['conditions']]
        if results and not (all(results) if rule['mode']=='all' else any(results)):continue
        out.append(fact)
    return out

def active_rules(c):return {k:r for k,r in definitions(c).items() if r['enabled'] and not by_ref(c,'workflow_suspension',r['id'])}

def owner(c,a,addr):
    p=identity.principal(c,a,addr)
    if not p or not p['active'] or p.get('change_required') or p['role'] not in ('owner','administrator'):raise Invalid('Select an active authorised administrator.')
    return addr

def inspect_policy(c,a,d):
    template=d.get('template');mode=d.get('mode');enabled=d.get('enabled');action=d.get('action')
    if template not in TEMPLATES or mode not in ('all','any') or type(enabled)!=bool or action not in ('internal_case','review_case'):raise Invalid('Choose a supported rule template, condition mode and internal action.')
    conditions=d.get('conditions',[])
    if not isinstance(conditions,list) or len(conditions)>12:raise Invalid('Use up to 12 conditions.')
    return dict(template=template,mode=mode,enabled=enabled,action=action,conditions=[parse_condition(x) for x in conditions],threshold=bounds_int(d.get('threshold'),0,365),run_minute=bounds_int(d.get('run_minute'),0,1439),due_days=bounds_int(d.get('due_days'),0,30),owner=owner(c,a,d.get('owner')),reason=clean(d.get('reason',''),600))

def run(c,a,now=None,actor='workflow.scheduler'):
    now=now or studio.clock();day=studio.local(now).date();minute=studio.local(now).hour*60+studio.local(now).minute
    rules=active_rules(c);created=0;skipped=0;reassess=0;failed=[]
    prior=all_of(c,'workflow_case');matching={};evaluated=set();active_ids={r['id'] for r in rules.values()}
    for key,r in rules.items():
        if minute<r['run_minute']:continue
        try:
            with c.begin_nested():
                owner(c,a,r['owner']);ff=facts(c,r,now);evaluated.add(r['id'])
                for f in ff:
                    fingerprint=fpna.sha(dict(rule_id=r['id'],target=f['target'],fact=f))
                    matching[(r['id'],f['target'])]=(fingerprint,f)
                    # One outstanding case per version and target. Changes to source facts are recorded on reassessment.
                    if any(x['rule_id']==r['id'] and x['target']==f['target'] and x['status'] in ('open','acknowledged','reassess') for x in prior):skipped+=1;continue
                    ref=fpna.sha([r['id'],f['target'],day.isoformat()])
                    if by_ref(c,'workflow_case',ref):skipped+=1;continue
                    row=add(c,'workflow_case',dict(rule_id=r['id'],key=key,version=r['version'],target=f['target'],fact=f,fingerprint=fingerprint,status='open',owner=r['owner'],action=r['action'],due=(day+timedelta(days=r['due_days'])).isoformat(),created_at=now.isoformat()),ref);audit(c,actor,'workflow.case.open',row['id']);created+=1
        except Invalid as e:failed.append(dict(rule=key,reason=str(e)))
    for x in prior:
        if x['status'] not in ('open','acknowledged','reassess'):continue
        found=matching.get((x['rule_id'],x['target']))
        if x['rule_id'] in active_ids and x['rule_id'] not in evaluated:continue
        current_fp,current_fact=found if found else (None,None)
        previous_fp=x.get('current_fingerprint',x['fingerprint'])
        if current_fp!=previous_fp or (x['rule_id'] not in active_ids and x['status']!='reassess'):
            x.update(status='reassess',reason='Approved rule or source evidence changed; not a confirmed resolution.',current_fingerprint=current_fp,current_fact=current_fact);save(c,'workflow_case',x);audit(c,actor,'workflow.case.reassess',x['id']);reassess+=1
    if failed: # log failures, never mark them as successful executions
        for e in failed:audit(c,actor,'workflow.rule.failed',e['rule'])
    return dict(created=created,skipped=skipped,reassess=reassess,failed=failed)

def install(a):
    @a.app.get('/api/workflows')
    def state(r:Request):
        a.get_actor(r)
        with tx() as c:return dict(templates=list(TEMPLATES),fields=sorted(NUMERIC|TEXT),rules=all_of(c,'workflow_rule'),suspensions=[x['rule_id'] for x in all_of(c,'workflow_suspension')],cases=all_of(c,'workflow_case'),owners=[a.ADMIN]+[x['email'] for x in all_of(c,'staff_identity') if x['active'] and not x['change_required'] and x['role']=='administrator'])
    @a.app.post('/api/workflows/preview')
    def preview(r:Request,d:dict):
        a.get_actor(r)
        with tx() as c:return dict(matches=facts(c,inspect_policy(c,a,d),studio.clock()),read_only=True)
    @a.app.post('/api/workflows/proposals')
    def prepare(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d);key=clean(d.get('key',''),80)
        if not all(ch.isascii() and (ch.isalnum() or ch in ('-','_')) for ch in key):raise Invalid('Use an alphanumeric rule key.')
        with tx() as c:
            all_versions=[x for x in all_of(c,'workflow_rule') if x['key']==key];v=max((x['version'] for x in all_versions),default=0)
            if d.get('expected_version')!=v or any(x['status']=='pending' for x in all_versions):raise Invalid('Version changed or review pending.')
            row=add(c,'workflow_rule',dict(key=key,version=v+1,**inspect_policy(c,a,d),status='pending',prepared_by=s['email']),key+':'+str(v+1));audit(c,s['email'],'workflow.prepare',row['id']);return row
    @a.app.post('/api/workflows/proposals/{id}/decision')
    def decide(r:Request,id:str,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        with tx() as c:
            row=a.must(c,'workflow_rule',id);choice=d.get('decision')
            if row['status']!='pending' or choice not in ('approve','reject'):raise Invalid('Review not pending or invalid decision.')
            if s['email']==row['prepared_by']:raise HTTPException(403,'Independent workflow review required.')
            if choice=='approve':owner(c,a,row['owner'])
            row.update(status='approved' if choice=='approve' else 'rejected',reviewed_by=s['email'],review_note=clean(d.get('note',''),600));save(c,'workflow_rule',row);audit(c,s['email'],'workflow.'+row['status'],id);return row
    @a.app.post('/api/workflows/proposals/{id}/suspend')
    def suspend(r:Request,id:str,d:dict):
        s=a.get_actor(r);identity.require(s,{'owner'});controls.confirm(d)
        with tx() as c:
            row=a.must(c,'workflow_rule',id)
            if row['status']!='approved' or by_ref(c,'workflow_suspension',id):raise Invalid('Only an active approved version may be suspended once.')
            out=add(c,'workflow_suspension',dict(rule_id=id,reason=clean(d.get('reason',''),600),actor=s['email']),id);audit(c,s['email'],'workflow.suspend',id);return out
    @a.app.post('/api/workflows/run')
    def run_now(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        with tx() as c:return run(c,a,actor=s['email'])
    @a.app.post('/api/workflows/cases/{id}/decision')
    def decision(r:Request,id:str,d:dict):
        s=a.get_actor(r);controls.confirm(d);choice=d.get('decision')
        if choice not in ('acknowledge','close'):raise Invalid('Choose acknowledge or close.')
        with tx() as c:
            row=a.must(c,'workflow_case',id)
            if row['owner']!=s['email'] and s['role']!='owner':raise HTTPException(403,'Assigned administrator or owner required.')
            if row['status'] not in ('open','acknowledged','reassess') or (choice=='acknowledge' and row['status']!='open'):raise Invalid('Case already decided.')
            if choice=='close':
                rule=next((x for x in active_rules(c).values() if x['id']==row['rule_id']),None)
                if rule and any(f['target']==row['target'] for f in facts(c,rule,studio.clock())):raise Invalid('Source exception still exists; acknowledge instead of claiming resolution.')
            row.update(status='closed' if choice=='close' else 'acknowledged',decision_note=clean(d.get('note',''),600),decided_by=s['email']);save(c,'workflow_case',row);audit(c,s['email'],'workflow.case.'+choice,id);return row
