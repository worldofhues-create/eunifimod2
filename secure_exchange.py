"""R19 authenticated, short-lived statement transport. No browser session/token sharing.
Trust anchors are provisioned out of band, never accepted from a submitted envelope.
Verified statements remain a provisional read model; this module never posts a journal.
"""
import base64, hashlib, json, os, re, time, uuid
from pathlib import Path
from fastapi import HTTPException, Request
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from engine import Invalid,month_date
from store import tx, INSTANCE, add, all_of, by_ref, audit
import controls, exchange, identity

SCHEMA='eunifi.finance.signed_statement.v1'
HEADER={'schema','audience','issued_at','expires_at','key_id','export_id','statement_sha256'}
TTL=900

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
def fingerprint(pub):return hashlib.sha256(pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
def sign(bundle,private,audience,now=None):
    exchange.validate(bundle)
    if not isinstance(private,Ed25519PrivateKey):raise Invalid('Ed25519 key required.')
    if not isinstance(audience,str) or not re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,79}',audience):raise Invalid('Invalid configured recipient audience.')
    now=int(time.time()) if now is None else now
    h=dict(schema=SCHEMA,audience=audience,issued_at=now,expires_at=now+TTL,key_id=fingerprint(private.public_key()),export_id=str(uuid.uuid4()),statement_sha256=bundle['sha256'])
    return dict(header=h,statement=bundle,signature=base64.urlsafe_b64encode(private.sign(canonical(h))).decode().rstrip('='))

def verify(envelope,public,expected,audience,now=None):
    now=int(time.time()) if now is None else now
    if not isinstance(public,Ed25519PublicKey) or not isinstance(envelope,dict) or set(envelope)!={'header','statement','signature'}:raise Invalid('Invalid signed statement envelope.')
    h=envelope['header'];sig=envelope['signature']
    if not isinstance(h,dict) or set(h)!=HEADER or h['schema']!=SCHEMA or h['audience']!=audience or h['key_id']!=fingerprint(public):raise Invalid('Statement trust anchor or audience mismatch.')
    if type(h['issued_at'])!=int or type(h['expires_at'])!=int or not h['issued_at']<=now+30 or not now<h['expires_at']<=h['issued_at']+TTL:raise Invalid('Statement envelope expired or invalid validity period.')
    try:
        u=uuid.UUID(h['export_id'])
        if u.version!=4 or str(u)!=h['export_id'] or not isinstance(sig,str) or not re.fullmatch(r'[A-Za-z0-9_-]{86}',sig):raise ValueError()
        public.verify(base64.urlsafe_b64decode(sig+'=='),canonical(h))
    except (InvalidSignature,ValueError,TypeError,AttributeError):raise Invalid('Invalid statement signature.')
    d=exchange.validate(envelope['statement'])
    if h['statement_sha256']!=envelope['statement']['sha256'] or any(d[k]!=expected.get(k) for k in ('organisation_id','entity_id','instance_id')):raise Invalid('Statement source identity or checksum mismatch.')
    return d

def private_key():
    path=os.getenv('HCF_EXCHANGE_PRIVATE_KEY_FILE','')
    if not path:raise Invalid('Signing key is not provisioned.')
    try:
        p=Path(path)
        if p.stat().st_mode&0o077:raise ValueError('Private key file permissions')
        key=serialization.load_pem_private_key(p.read_bytes(),password=None)
        if not isinstance(key,Ed25519PrivateKey):raise ValueError('Wrong key type')
        return key
    except (OSError,ValueError,TypeError):raise Invalid('Signing key unavailable or incorrectly provisioned.')

def configured_trust():
    path=os.getenv('HCF_EXCHANGE_TRUST_FILE','')
    if not path:raise Invalid('Trusted peer registry is not provisioned.')
    try:
        p=Path(path)
        if p.stat().st_size>131072:raise ValueError()
        rows=json.loads(p.read_text());result={}
        if not isinstance(rows,list) or len(rows)>100:raise ValueError()
        for r in rows:
            if not isinstance(r,dict) or set(r)!={'organisation_id','entity_id','instance_id','public_key_pem'}:raise ValueError()
            if not all(isinstance(r[k],str) and r[k] for k in r):raise ValueError()
            if r['organisation_id']!=INSTANCE.organisation_id or r['instance_id']==INSTANCE.instance_id or r['entity_id']==INSTANCE.entity_id:raise ValueError()
            pub=serialization.load_pem_public_key(r['public_key_pem'].encode())
            if not isinstance(pub,Ed25519PublicKey):raise ValueError()
            kid=fingerprint(pub)
            if kid in result:raise ValueError()
            result[kid]=(pub,{k:r[k] for k in ('organisation_id','entity_id','instance_id')})
        return result
    except (OSError,ValueError,TypeError,KeyError):raise Invalid('Invalid deployment-managed peer registry.')

def import_statement(c,envelope,actor,today):
    h=envelope.get('header') if isinstance(envelope,dict) else None
    kid=h.get('key_id') if isinstance(h,dict) else None
    peers=configured_trust()
    if not isinstance(kid,str) or kid not in peers:raise Invalid('Source signing key is not trusted.')
    audience=os.getenv('HCF_EXCHANGE_RECEIVER_AUDIENCE','')
    if not audience:raise Invalid('Receiver audience is not configured.')
    pub,expected=peers[kid];d=verify(envelope,pub,expected,audience)
    if d['as_of']>=today:raise Invalid('Only completed periods may enter the provisional read model.')
    # One source entity and completed reporting period; changed versions require review, never silent overwrite.
    ref=hashlib.sha256(canonical([d['organisation_id'],d['entity_id'],d['period']])).hexdigest()
    existing=by_ref(c,'verified_statement',ref)
    if existing:
        if existing['sha256']==envelope['statement']['sha256']:return {'id':existing['id'],'status':'duplicate_verified','sha256':existing['sha256']}
        raise Invalid('A different statement for this entity and period already exists; review revision offline.')
    row=add(c,'verified_statement',dict(organisation_id=d['organisation_id'],entity_id=d['entity_id'],instance_id=d['instance_id'],period=d['period'],source_sha=d['source_sha'],sha256=envelope['statement']['sha256'],key_id=kid,export_id=h['export_id'],verified_at=int(time.time()),statement=envelope['statement'],signature=envelope['signature'],header=h,qualification='Signature verified at ingestion; provisional read model only, not statutory accounts or ledger postings.'),ref)
    audit(c,actor,'exchange.verified_import',row['id']);return {'id':row['id'],'status':'verified_provisional','sha256':row['sha256']}

def install(a):
    @a.app.get('/api/exchange/security')
    def security(r:Request):
        s=a.get_actor(r)
        with tx() as c:
            rows=[{k:v for k,v in x.items() if k not in ('statement','signature','header')} for x in all_of(c,'verified_statement')]
        return dict(signing_configured=bool(os.getenv('HCF_EXCHANGE_PRIVATE_KEY_FILE') and os.getenv('HCF_EXCHANGE_AUDIENCE')),receiver_configured=bool(os.getenv('HCF_EXCHANGE_TRUST_FILE') and os.getenv('HCF_EXCHANGE_RECEIVER_AUDIENCE')),imports=rows,identity='First-party password / OTP / server-side sessions; no Better Auth dependency.')
    @a.app.post('/api/exchange/signed-statement')
    def signed(r:Request,d:dict):
        s=a.get_actor(r);identity.require(s,{'owner'});controls.confirm(d);month=d.get('month')
        if month_date(month,31)>=a.today():raise Invalid('Completed reporting month required.')
        with tx() as c:
            envelope=sign(exchange.build(c,month),private_key(),os.getenv('HCF_EXCHANGE_AUDIENCE',''))
            audit(c,s['email'],'exchange.signed_export',envelope['header']['export_id']);return envelope
    @a.app.post('/api/exchange/verified-import')
    def receive(r:Request,d:dict):
        s=a.get_actor(r);identity.require(s,{'owner'});controls.confirm(d)
        with tx() as c:return import_statement(c,d.get('envelope'),s['email'],a.today().isoformat())
