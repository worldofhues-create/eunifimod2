"""Named internal finance principals and separation-of-duties workflow.
Default-deny for scoped roles. No tenant switching or public registration.
"""
import hashlib,hmac,secrets,time
from fastapi import HTTPException,Request
from engine import Invalid,clean,email,iso,money
from store import tx,all_of,by_id,by_ref,add,save,audit,sec_get,sec_set,sec_del
import books
ROLES={'administrator','finance_maker','finance_reviewer'}
SCOPED={'finance_maker','finance_reviewer'}
COMMON={('GET','/control'),('GET','/'),('GET','/api/session'),('POST','/api/auth/logout'),('POST','/api/auth/logout-all'),('GET','/api/auth/sessions'),('POST','/api/auth/sessions/revoke'),('POST','/api/identity/password'),('GET','/api/governance'),('GET','/api/books')}
EXTRA={'finance_maker':{('POST','/api/governance/proposals')},'finance_reviewer':{('POST','/api/governance/proposals/{id}/decision')}}

def hash_pw(p):
    salt=secrets.token_bytes(16);return salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()

def check_pw(p,encoded):
    try:
        salt,expected=encoded.split(':');actual=hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex();return hmac.compare_digest(actual,expected)
    except Exception:return False

def owner_version(a):return a.digest('owner:'+a.ADMIN+':'+a.PASSWORD)

def principal(c,a,addr):
    if addr==a.ADMIN and a.ADMIN and a.PASSWORD:return dict(email=addr,role='owner',version=owner_version(a),password_hash=a.PASSWORD,active=True,change_required=False)
    return by_ref(c,'staff_identity',addr)

def public(p):return {k:v for k,v in p.items() if k not in ('password_hash','version','invite_expires')}

def authorize(r,s):
    path=getattr(r.scope.get('route'),'path',r.url.path);route=(r.method,path)
    if s.get('change_required') and route not in {('GET','/'),('GET','/control'),('GET','/api/session'),('POST','/api/auth/logout'),('POST','/api/auth/logout-all'),('POST','/api/identity/password')}:raise HTTPException(403,'Set your personal password before continuing.')
    if s['role']=='owner':return
    if path.startswith('/api/identity/') and path!='/api/identity/password':raise HTTPException(403,'Owner permission required.')
    if s['role']=='administrator':return
    if route not in COMMON|EXTRA.get(s['role'],set()):raise HTTPException(403,'This finance role does not have that permission.')

def require(s,roles):
    if s['role'] not in roles:raise HTTPException(403,'Insufficient permission.')

def parse_journal(a,d):
    if d.get('confirm') is not True:raise Invalid('Confirm reviewed source evidence.')
    dt=iso(d.get('date'));key=clean(d.get('reference',''),100);lines=d.get('lines',[])
    if dt>a.today().isoformat() or not isinstance(lines,list) or not 2<=len(lines)<=100:raise Invalid('Invalid journal date or lines.')
    if any(not isinstance(l,dict) or l.get('account') in books.CONTROL or l.get('account') not in books.CHART for l in lines):raise Invalid('Use valid non-control accounts; control accounts require source workflows.')
    entries=[books.line(l.get('account'),money(l.get('debit','0')),money(l.get('credit','0'))) for l in lines]
    if any(x['debit']<0 or x['credit']<0 or (x['debit']>0)==(x['credit']>0) for x in entries) or sum(x['debit'] for x in entries)!=sum(x['credit'] for x in entries):raise Invalid('Journal must be balanced, with a positive debit or credit on each line.')
    flow=d.get('flow','operating')
    if flow not in ('operating','investing','financing','transfer'):raise Invalid('Invalid cash flow classification.')
    if flow=='transfer' and sum(x['debit']-x['credit'] for x in entries if books.CHART[x['account']][2]=='cash')!=0:raise Invalid('Transfer must net to zero across cash accounts.')
    return dict(date=dt,reference=key,lines=entries,memo=clean(d.get('memo',''),600),flow=flow)

def approval_required(c):
    import os
    return os.getenv('JOURNAL_APPROVAL_REQUIRED')=='1' or bool(by_ref(c,'governance_policy','journal_approval'))

def install(a):
    @a.app.get('/static/control.js')
    def control_script():
        return a.Response((a.ROOT/'static/control.js').read_text(),media_type='application/javascript')
    @a.app.get('/control')
    def control(r:Request):
        a.get_actor(r);return a.HTMLResponse((a.ROOT/'static/control.html').read_text())
    @a.app.get('/api/identity/staff')
    def staff(r:Request):
        s=a.get_actor(r);require(s,{'owner'})
        with tx() as c:return [public(p) for p in all_of(c,'staff_identity')]
    @a.app.post('/api/identity/staff')
    def invite(r:Request,d:dict):
        s=a.get_actor(r);require(s,{'owner'})
        if d.get('confirm') is not True:raise Invalid('Explicit owner confirmation required.')
        addr=email(d.get('email',''));role=d.get('role');name=clean(d.get('name',''),100)
        if role not in ROLES or addr==a.ADMIN:raise Invalid('Invalid staff role or email.')
        temporary=secrets.token_urlsafe(24)
        with tx() as c:
            p=by_ref(c,'staff_identity',addr)
            if p:raise Invalid('Account already exists; revoke or reset it explicitly.')
            p=add(c,'staff_identity',dict(email=addr,name=name,role=role,active=True,version=secrets.token_hex(16),password_hash=hash_pw(temporary),change_required=True,invite_expires=int(time.time()+86400)),addr);audit(c,s['email'],'staff.invite',p['id'])
        return {'staff':public(p),'temporary_password':temporary,'expires_hours':24}
    @a.app.post('/api/identity/staff/{id}/access')
    def access(r:Request,id:str,d:dict):
        s=a.get_actor(r);require(s,{'owner'})
        if d.get('confirm') is not True or d.get('action') not in ('revoke','reset'):raise Invalid('Choose and confirm revoke or reset.')
        temporary=None
        with tx() as c:
            p=a.must(c,'staff_identity',id);p['version']=secrets.token_hex(16)
            if d['action']=='revoke':p['active']=False;p['password_hash']='';p['invite_expires']=0
            else:
                temporary=secrets.token_urlsafe(24);p.update(active=True,password_hash=hash_pw(temporary),change_required=True,invite_expires=int(time.time()+86400))
            save(c,'staff_identity',p);audit(c,s['email'],'staff.'+d['action'],id)
        return {'staff':public(p),'temporary_password':temporary}
    @a.app.post('/api/identity/password')
    def change(r:Request,d:dict):
        s=a.get_actor(r)
        if s['role']=='owner':raise Invalid('Owner credentials are managed through secure deployment configuration.')
        pw=d.get('password');old=d.get('current_password')
        if not isinstance(pw,str) or not 14<=len(pw)<=128 or not isinstance(old,str) or len(old)>512 or pw==old:raise Invalid('Use a new password of 14–128 characters.')
        with tx() as c:
            p=principal(c,a,s['email'])
            if not p or p['version']!=s['version'] or not p['active'] or not check_pw(old,p['password_hash']):raise HTTPException(403,'Current password could not be verified.')
            p.update(password_hash=hash_pw(pw),change_required=False,invite_expires=0,version=secrets.token_hex(16));save(c,'staff_identity',p);sec_del(c,'session:'+a.digest(r.cookies['hcf_session']));audit(c,s['email'],'staff.password_change',p['id'])
        res=a.JSONResponse({'status':'sign_in_again'});res.delete_cookie('hcf_session',path='/');return res
    @a.app.get('/api/governance')
    def governance(r:Request):
        s=a.get_actor(r)
        with tx() as c:return {'role':s['role'],'approval_required':approval_required(c),'proposals':all_of(c,'journal_proposal')}
    @a.app.post('/api/governance/enable')
    def enable(r:Request,d:dict):
        s=a.get_actor(r);require(s,{'owner'})
        if d.get('confirm') is not True:raise Invalid('Confirm enabling two-person journal approval.')
        with tx() as c:
            if not any(x['active'] and not x['change_required'] and x['role']=='finance_reviewer' for x in all_of(c,'staff_identity')):raise Invalid('Enroll an active finance reviewer first.')
            if not by_ref(c,'governance_policy','journal_approval'):
                add(c,'governance_policy',dict(enabled=True,actor=s['email']),'journal_approval');audit(c,s['email'],'governance.enable','journal_approval')
        return {'approval_required':True}
    @a.app.post('/api/governance/proposals')
    def submit(r:Request,d:dict):
        s=a.get_actor(r);require(s,{'owner','administrator','finance_maker'})
        with tx() as c:
            if d.get('type','manual')=='reversal':
                if d.get('confirm') is not True:raise Invalid('Confirm reviewed reversal evidence.')
                j=a.must(c,'journal',d.get('journal_id'));dt=iso(d.get('date'))
                if j['source']!='manual' or not j['date']<=dt<=a.today().isoformat():raise Invalid('Invalid manual reversal and date.')
                data=dict(date=dt,reference='reversal:'+j['id'],lines=[books.line(x['account'],x['credit'],x['debit'],x.get('party')) for x in j['lines']],memo=clean(d.get('memo',''),600),flow=j['flow'],type='reversal',reversal_of=j['id'])
                key=data['reference']
            elif d.get('type','manual')=='manual':
                data=dict(**parse_journal(a,d),type='manual',reversal_of=None);key='manual:'+data['reference']
            else:raise Invalid('Unknown proposal type.')
            if by_ref(c,'journal',key) or by_ref(c,'journal_proposal',key):raise Invalid('Reference already used.')
            p=add(c,'journal_proposal',dict(**data,maker=s['email'],status='pending',reviewer=None),key);audit(c,s['email'],'journal.propose',p['id']);return p
    @a.app.post('/api/governance/proposals/{id}/decision')
    def decision(r:Request,id:str,d:dict):
        s=a.get_actor(r);require(s,{'owner','finance_reviewer'})
        if d.get('confirm') is not True or d.get('decision') not in ('approve','reject'):raise Invalid('Explicit approval or rejection required.')
        reason=clean(d.get('reason',''),600)
        with tx() as c:
            p=a.must(c,'journal_proposal',id)
            if p['maker']==s['email']:raise HTTPException(403,'Maker cannot review their own proposal.')
            if p['status']!='pending':raise Invalid('Proposal already reviewed.')
            if d['decision']=='approve':
                j=books.post(c,p['type'],p['ref'],p['date'],p['lines'],s['email'],p['memo'],p['flow'],p['reversal_of']);p['journal_id']=j['id']
            p.update(status='approved' if d['decision']=='approve' else 'rejected',reviewer=s['email'],review_reason=reason);save(c,'journal_proposal',p);audit(c,s['email'],'journal.'+p['status'],p['id']);return p
