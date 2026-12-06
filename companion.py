"""Optional explicit work-session companion. No URLs, content, location, keystrokes,
process inventory or screenshots. Samples are coarse counts, never hours or salary.
A separate scoped bearer token is issued only to an authenticated employee; revoking
portal access/version or the device invalidates it. No cookie authentication on pulse.
"""
from datetime import datetime,timezone,timedelta
import secrets,time,re
from fastapi import Request,HTTPException
from engine import Invalid,clean
from store import tx,all_of,by_id,by_ref,add,save,audit,sec_get,sec_set,sec_del,records,TENANT
from sqlalchemy import delete
import controls,workforce
TTL=30*86400
STATES={'active','idle','locked','unknown'}
TOKEN_RE=re.compile(r'^Bearer ([A-Za-z0-9_-]{43})$')
NOTICE='Optional browser-level activity samples during an open, unpaused attendance session. No browsing history or location. Sample counts are not work hours, performance or payroll evidence. Activity samples expire after 30 days.'

def allowed_origin(r):
    # Dedicated bearer-only endpoint; never interpret a cookie as authority. Chrome extension
    # service workers use explicit host permissions and credentials: omit.
    origin=r.headers.get('origin')
    return bool(TOKEN_RE.fullmatch(r.headers.get('authorization',''))) and (origin is None or bool(re.fullmatch(r'chrome-extension://[a-p]{32}',origin))) and not r.headers.get('cookie')

def expire_samples(c):
    # Delete only optional telemetry; never alter attendance, accounting or audit records.
    cutoff=(workforce.day_now()-timedelta(days=30)).isoformat()
    ids=[x['id'] for x in all_of(c,'companion_sample') if x['date']<cutoff]
    for id in ids:c.execute(delete(records).where(records.c.tenant==TENANT,records.c.kind=='companion_sample',records.c.id==id))
    if ids:audit(c,'companion.retention','companion.expire',str(len(ids)))
    return len(ids)

def visible(c,eid):
    return dict(notice=NOTICE,devices=[{k:v for k,v in x.items() if k!='token_key'} for x in all_of(c,'companion_device') if x['employee_id']==eid],samples=[x for x in all_of(c,'companion_sample') if x['employee_id']==eid][-90:])

def install(a):
    @a.app.get('/api/people/companion')
    def own(r:Request):
        s=a.people_actor(r)
        with tx() as c:
            expire_samples(c);return visible(c,s['employee_id'])
    @a.app.post('/api/people/companion/delete-samples')
    def erase(r:Request,d:dict):
        s=a.people_actor(r);controls.confirm(d)
        with tx() as c:
            ids=[x['id'] for x in all_of(c,'companion_sample') if x['employee_id']==s['employee_id']]
            for id in ids:c.execute(delete(records).where(records.c.tenant==TENANT,records.c.kind=='companion_sample',records.c.id==id))
            audit(c,s['email'],'companion.samples.erase',str(len(ids)));return {'deleted':len(ids)}
    @a.app.post('/api/people/companion/pair')
    def pair(r:Request,d:dict):
        s=a.people_actor(r);controls.confirm(d)
        if d.get('consent') is not True:raise Invalid('Explicit optional companion consent required.')
        name=clean(d.get('name',''),80);token=secrets.token_urlsafe(32);key='companion:'+a.digest(token)
        with tx() as c:
            emp=a.must(c,'employee',s['employee_id'])
            if emp.get('people_version')!=s['version'] or not emp.get('people_enabled') or emp['status']!='active' or emp['email']!=s['email']:raise HTTPException(401,'Employee access revoked.')
            now=int(time.time());active=[x for x in all_of(c,'companion_device') if x['employee_id']==emp['id'] and not x.get('revoked_at') and x['expires_at']>now]
            if len(active)>=3:raise Invalid('Revoke an existing device before pairing another.')
            row=add(c,'companion_device',dict(employee_id=emp['id'],name=name,consent_notice=NOTICE,consented_at=now,expires_at=now+TTL,revoked_at=None,token_key=key))
            sec_set(c,key,dict(device_id=row['id'],employee_id=emp['id'],version=emp['people_version']),TTL);audit(c,s['email'],'companion.pair',row['id'])
            return dict(device_id=row['id'],token=token,expires_at=row['expires_at'],notice=NOTICE)
    @a.app.post('/api/people/companion/{id}/revoke')
    def revoke(r:Request,id:str,d:dict):
        s=a.people_actor(r);controls.confirm(d)
        with tx() as c:
            row=by_id(c,'companion_device',id)
            if not row or row['employee_id']!=s['employee_id']:raise HTTPException(404,'Device not found.')
            if not row['revoked_at']:
                row['revoked_at']=int(time.time());save(c,'companion_device',row);sec_del(c,row['token_key']);audit(c,s['email'],'companion.revoke',id)
            return {'status':'revoked'}
    @a.app.post('/api/companion/pulse')
    def pulse(r:Request,d:dict):
        if not allowed_origin(r):raise HTTPException(401,'Companion credential required.')
        token=TOKEN_RE.fullmatch(r.headers['authorization']).group(1);key='companion:'+a.digest(token)
        if set(d)!={'state'} or not isinstance(d['state'],str) or d['state'] not in STATES:raise Invalid('Only a coarse activity state is accepted.')
        with tx() as c:
            s=sec_get(c,key);device=by_id(c,'companion_device',s['device_id']) if s else None;emp=by_id(c,'employee',s['employee_id']) if s else None
            now=int(time.time())
            if not emp or not device or device.get('revoked_at') or device['expires_at']<=now or emp['status']!='active' or not emp.get('people_enabled') or emp.get('people_version')!=s['version'] or device['employee_id']!=emp['id'] or device['token_key']!=key:raise HTTPException(401,'Companion pairing expired or revoked.')
            expire_samples(c)
            sess=next((x for x in all_of(c,'attendance') if x['employee_id']==emp['id'] and x['status']=='open'),None)
            if not sess or any(x['attendance_id']==sess['id'] and not x['end'] for x in all_of(c,'work_pause')):return dict(status='inactive',notice='No open unpaused attendance; sample discarded.')
            # Only collect on the organisation's local session day; stale forgotten sessions
            # require a real checkout/correction and cannot support indefinite monitoring.
            day=workforce.day_now().isoformat();started=workforce.parse(sess['start'])
            if started.date().isoformat()!=day:return dict(status='inactive',notice='Stale or cross-day session; sample discarded.')
            ref=device['id']+':'+sess['id']+':'+day;row=by_ref(c,'companion_sample',ref)
            if row and now-row['last_sample']<240:return dict(status='rate_limited',notice='At most one sample per four minutes.')
            if not row:row=add(c,'companion_sample',dict(employee_id=emp['id'],device_id=device['id'],attendance_id=sess['id'],date=day,last_sample=0,counts={x:0 for x in sorted(STATES)}),ref)
            row['counts'][d['state']]+=1;row['last_sample']=now;save(c,'companion_sample',row)
            return dict(status='sampled',notice=NOTICE)
