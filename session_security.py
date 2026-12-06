"""First-party account sessions: no Better Auth dependency, shared token or third-party cookie.
Session selectors are opaque display IDs, never raw cookies, CSRF tokens or HMAC keys.
"""
import time
from fastapi import Request,HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select,delete
from store import tx,security,sec_del,audit
from engine import Invalid

def rows_for(c,addr,prefix='session:'):
    rows=c.execute(select(security).where(security.c.key.startswith(prefix),security.c.expiry>int(time.time()))).mappings()
    return [x for x in rows if x['data'].get('email')==addr]

def install(a):
    @a.app.get('/api/auth/sessions')
    def sessions(r:Request):
        s=a.get_actor(r);key='session:'+a.digest(r.cookies['hcf_session'])
        with tx() as c:
            return {'sessions':[dict(id=x['data'].get('session_id'),created=x['data'].get('issued_at'),expires=x['expiry'],current=x['key']==key) for x in rows_for(c,s['email']) if x['data'].get('version')==s['version']], 'policy':'First-party OTP, opaque HttpOnly sessions, eight-hour expiry. No Better Auth.'}
    @a.app.post('/api/auth/sessions/revoke')
    def revoke(r:Request,d:dict):
        s=a.get_actor(r);ident=d.get('session_id')
        if d.get('confirm') is not True or not isinstance(ident,str) or not 12<=len(ident)<=64:raise Invalid('Confirm a specific session to revoke.')
        current='session:'+a.digest(r.cookies['hcf_session'])
        with tx() as c:
            found=next((x for x in rows_for(c,s['email']) if x['data'].get('session_id')==ident and x['data'].get('version')==s['version']),None)
            if not found:raise HTTPException(404,'Session not found.')
            sec_del(c,found['key']);audit(c,s['email'],'auth.session.revoke',ident)
        res=JSONResponse({'status':'revoked','current':found['key']==current})
        if found['key']==current:res.delete_cookie('hcf_session',path='/')
        return res
    @a.app.post('/api/auth/logout-all')
    def logout_all(r:Request,d:dict):
        s=a.get_actor(r)
        if d.get('confirm') is not True:raise Invalid('Confirm signing out of all sessions and pending sign-in challenges.')
        with tx() as c:
            keys=[x['key'] for prefix in ('session:','otp:') for x in rows_for(c,s['email'],prefix)]
            for key in keys:sec_del(c,key)
            audit(c,s['email'],'auth.logout_all','admin')
        res=JSONResponse({'status':'signed_out','revoked':len(keys)});res.delete_cookie('hcf_session',path='/');res.delete_cookie('hcf_challenge',path='/');return res
