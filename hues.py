"""R16 bounded autonomous exception coordination. No LLM, payment, payroll or posting authority."""
from fastapi import Request,HTTPException
from engine import Invalid,clean,iso
from store import tx,all_of,by_id,by_ref,add,save,audit
import studio,fpna,controls

KEYS=tuple(k for k in studio.CATALOG if k not in ('cfo_monthly','cfo_board'))

def policy(c):return max(all_of(c,'hues_policy'),key=lambda r:r['version'],default=None)
def findings(c,now):
    p=policy(c);out=[]
    if not p or not p['enabled']:return out
    for k in p['rules']:
        r=studio.latest(c,'studio_rule',k)
        if not r or not r['enabled']:continue
        for match in studio.evaluate(c,r,now):
            item=dict(rule=k,rule_version=r['version'],policy_version=p['version'],**match)
            item['sha']=fpna.sha(item);out.append(item)
    return out

def run(c,a,now=None,actor='hues.scheduler'):
    now=now or studio.clock();out=findings(c,now);active={x['sha'] for x in out};created=0;closed=0
    # Same evidence can recur. Reopen via a fresh event sequence, never edit original facts.
    prior=all_of(c,'hues_case')
    for row in prior:
        if row['status'] in ('open','assigned') and row['finding']['sha'] not in active:
            row.update(status='needs_reassessment',resolution='Evidence or approved rule changed; not a confirmed resolution.');save(c,'hues_case',row);audit(c,actor,'hues.reassess',row['id']);closed+=1
    for item in out:
        matches=[x for x in prior if x['finding']['sha']==item['sha']]
        if any(x['status'] in ('open','assigned','acknowledged') for x in matches):continue
        if len(matches)>=100:continue  # bounded recurrence; reviewed by operator
        row=add(c,'hues_case',dict(finding=item,status='open',created_at=now.isoformat(),created_by=actor),item['sha']+':'+str(len(matches)+1));audit(c,actor,'hues.case.open',row['id']);created+=1
    return dict(created=created,reassessment=closed,active=len(active))

def install(a):
    @a.app.get('/api/hues')
    def state(r:Request):
        a.get_actor(r)
        with tx() as c:return {'policy':policy(c),'rules':list(KEYS),'cases':all_of(c,'hues_case'),'preview':findings(c,studio.clock()),'owners':[dict(email=x['email'],name=x['name']) for x in all_of(c,'staff_identity') if x['active'] and not x['change_required'] and x['role']=='administrator']+[dict(email=a.ADMIN,name='Organisation owner')]}
    @a.app.post('/api/hues/policy')
    def configure(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        if s['role']!='owner':raise HTTPException(403,'Owner authority required.')
        rules=d.get('rules');enabled=d.get('enabled')
        if type(enabled)!=bool or not isinstance(rules,list) or any(not isinstance(x,str) or x not in KEYS for x in rules) or len(set(rules))!=len(rules):raise Invalid('Choose supported deterministic rules.')
        with tx() as c:
            p=policy(c);version=p['version']+1 if p else 1
            if d.get('expected_version')!=version-1:raise Invalid('Policy version changed.')
            row=add(c,'hues_policy',dict(version=version,enabled=enabled,rules=rules,reason=clean(d.get('reason',''),600),actor=s['email']),str(version));audit(c,s['email'],'hues.policy',row['id']);return row
    @a.app.post('/api/hues/run')
    def evaluate(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        with tx() as c:return run(c,a,actor=s['email'])
    @a.app.post('/api/hues/cases/{id}/decision')
    def decide(r:Request,id:str,d:dict):
        s=a.get_actor(r);controls.confirm(d);choice=d.get('decision');note=clean(d.get('note',''),600)
        with tx() as c:
            row=a.must(c,'hues_case',id)
            if choice=='assign':
                if row['status']!='open' or row['finding']['sha'] not in {x['sha'] for x in findings(c,studio.clock())}:raise Invalid('Case stale or no longer open; refresh evidence.')
                owner=d.get('owner');import identity
                p=identity.principal(c,a,owner)
                if not p or not p['active'] or p.get('change_required') or p['role'] not in ('owner','administrator'):raise Invalid('Assign to an active authorised administrator.')
                due=iso(d.get('due'))
                if due<a.today().isoformat():raise Invalid('Use a current or future action deadline.')
                row.update(status='assigned',owner=owner,due=due)
            elif choice=='acknowledge':
                if row['status'] not in ('open','assigned','needs_reassessment'):raise Invalid('Case not awaiting review.')
                if row.get('owner') and row['owner']!=s['email'] and s['role']!='owner':raise HTTPException(403,'Assigned owner or organisation owner required.')
                row.update(status='acknowledged',resolution='Acknowledged, not proof of financial resolution.')
            else:raise Invalid('Only internal assignment or acknowledgement supported.')
            row.update(decided_by=s['email'],decision_note=note);save(c,'hues_case',row);audit(c,s['email'],'hues.case.'+choice,id);return row
