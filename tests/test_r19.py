"""Synthetic R19 final commissioning evidence, no real account or provider credentials."""
import copy,hashlib,io,json,os,re,tempfile,subprocess,time
from datetime import date
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='e'*64,ADMIN_EMAIL='r19-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test fixture only',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-r19-owner-password';salt=b'R'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from pypdf import PdfReader
import app as a, fpna, secure_exchange as sx, board_pack, projects
from store import tx,add,all_of,save,by_ref
from engine import Invalid
import pytest


def test_r19_report_identity_and_exchange(monkeypatch,tmp_path):
    monkeypatch.setattr(board_pack,'NOTICE','ILLUSTRATIVE SYNTHETIC DATA / '+board_pack.NOTICE)
    monkeypatch.setattr(a,'today',lambda:date(2026,12,6));sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    def start(c,addr=a.ADMIN,secret=pw):
        z=c.post('/api/auth/start',json={'email':addr,'password':secret});assert z.status_code==200,z.text
        return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    def sign(c,addr=a.ADMIN,secret=pw):
        code=start(c,addr,secret);assert c.post('/api/auth/verify',json={'code':code}).status_code==200
        return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    c=TestClient(a.app);h=sign(c)
    def post(path,d,expected=200,client=c,headers=h):
        r=client.post('/api/'+path,json={**d,'confirm':True},headers=headers);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
    # Real sealed books; no source from illustrative CFO template.
    def journal(dt,ref,lines,flow='operating'):return post('books/journal',dict(date=dt,reference=ref,memo='Synthetic R19 fixture',flow=flow,lines=lines))
    journal('2026-10-31','R19-OPEN',[dict(account='1100',debit='10000'),dict(account='3100',credit='10000')],'financing')
    journal('2026-11-03','R19-INCOME',[dict(account='1100',debit='2000'),dict(account='4200',credit='2000')])
    journal('2026-11-04','R19-COST',[dict(account='5200',debit='500'),dict(account='1100',credit='500')])
    post('fpna/budgets',dict(month='2026-11',revenue='2500',expense='800',reason='Reviewed illustrative budget'))
    post('fpna/forecasts',dict(base_month='2026-11',reserve='1000',reason='Synthetic scenario',months=[dict(revenue='2000',payroll='500',operating_cost='500',collection_rate='50',supplier_payment_rate='50')]))
    r=post('cfo/board-packs',dict(month='2026-11'));assert r['status']=='provisional'
    assert post('cfo/board-packs',dict(month='2026-11'))['id']==r['id']
    data=get('cfo/board-packs/'+r['id']+'.json');s=data['snapshot'];assert len(board_pack.sections(s))==15 and s['current']['pnl']['profit']==150000 and s['current']['cash_flow']['closing']==1150000 and s['current']['balance_sheet']['balanced']
    with tx() as db:assert s['source_manifest']['ledger_sha']==fpna.ledger_sha(db,'2026-11-30') and len(s['source_manifest']['journal_ids'])==3
    assert s['manifest_sha']==fpna.sha(s['source_manifest']) and data['sha']==fpna.sha(s)
    assert s['prior']['cash_flow']['closing']==1000000
    assert s['current']['fpna']['budget']['profit']==170000
    pdf=c.get('/api/cfo/board-packs/'+r['id']+'.pdf');assert pdf.status_code==200 and hashlib.sha256(pdf.content).hexdigest()==r['pdf_sha'];pages=PdfReader(io.BytesIO(pdf.content)).pages;text=' '.join(x.extract_text() or '' for x in pages);assert len(pages)>=15 and 'PROVISIONAL MANAGEMENT PACK' in text and 'Recorded profit and loss' in text and 'The next thirteen weeks' in text and 'No saved weekly forecast' in text and 'One frozen source record' in text
    # Optional capture only when explicitly requested by local verification operator.
    if os.environ.get('R19_CAPTURE_DIR'):
        p=Path(os.environ['R19_CAPTURE_DIR']);p.mkdir(parents=True,exist_ok=True);(p/'R19_Board_Illustrative.pdf').write_bytes(pdf.content)
    journal('2026-11-20','R19-LATER',[dict(account='1100',debit='100'),dict(account='4200',credit='100')]);assert c.get('/api/cfo/board-packs/'+r['id']+'.pdf').content==pdf.content
    second=post('cfo/board-packs',dict(month='2026-11'));assert second['id']!=r['id'];assert get('cfo/board-packs/'+second['id']+'.json')['snapshot']['current']['fpna']['forecast']['stale']
    post('cfo/board-packs',dict(month='2026-12'),422);assert TestClient(a.app).get('/api/cfo/board-packs/'+r['id']+'.pdf').status_code==401
    with tx() as db:
        row=all_of(db,'cfo_board_pack')[0]
        with pytest.raises(Invalid):save(db,'cfo_board_pack',row)
    # Approved opt-in routine generates the completed-month board pack once without external delivery.
    import studio
    from datetime import datetime,timezone
    monkeypatch.setattr(studio,'clock',lambda:datetime(2026,12,6,9,tzinfo=timezone.utc))
    post('studio/rules/cfo_board',dict(expected_version=0,enabled=True,email_enabled=False,threshold=1,run_minute=0,reason='Synthetic scheduled board policy'))
    assert get('studio/preview/cfo_board')['matches'][0]['target']=='2026-11';n=len(sent)
    assert post('studio/run',{})==dict(created=1,skipped=0,failed=0,reports=1)
    assert post('studio/run',{})==dict(created=0,skipped=1,failed=0,reports=0) and len(sent)==n
    with tx() as db:
        run=by_ref(db,'studio_execution','cfo_board:2026-11');assert run['board_pack_id'] and not run['snapshot_id']
    assert c.get('/api/cfo/board-packs/'+run['board_pack_id']+'.pdf').status_code==200
    # First-party sessions. A named principal cannot revoke another user's sessions.
    other=TestClient(a.app);oh=sign(other);ss=get('auth/sessions')['sessions'];assert len(ss)==2 and sum(x['current'] for x in ss)==1
    assert 'csrf' not in json.dumps(ss) and c.cookies.get('hcf_session') not in json.dumps(ss)
    member=post('identity/staff',dict(name='Synthetic maker',email='r19-maker@example.test',role='finance_maker'));mc=TestClient(a.app);mh=sign(mc,member['staff']['email'],member['temporary_password'])
    post('identity/password',dict(current_password=member['temporary_password'],password='synthetic-maker-new-password'),client=mc,headers=mh);mh=sign(mc,member['staff']['email'],'synthetic-maker-new-password')
    assert len(get('auth/sessions',mc)['sessions'])==1
    post('auth/sessions/revoke',dict(session_id=ss[0]['id']),404,mc,mh);post('cfo/board-packs',dict(month='2026-11'),403,mc,mh)
    victim=next(x for x in ss if not x['current']);post('auth/sessions/revoke',dict(session_id=victim['id']));assert other.get('/api/session').status_code==401
    # Sign with a disposable key; Node verifies the exact Python-generated envelope.
    key=Ed25519PrivateKey.generate();keyfile=tmp_path/'private.pem';keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));keyfile.chmod(0o600)
    pem=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    monkeypatch.setenv('HCF_EXCHANGE_PRIVATE_KEY_FILE',str(keyfile));monkeypatch.setenv('HCF_EXCHANGE_AUDIENCE','eunifi.finance');env=post('exchange/signed-statement',dict(month='2026-11'));d=env['statement']['content'];expected={k:d[k] for k in ('organisation_id','entity_id','instance_id')};assert sx.verify(env,key.public_key(),expected,'eunifi.finance')['period']=='2026-11'
    assert post('exchange/signed-statement',dict(month='2026-12'),422)
    for case in ('signature','audience','expired','entity','content'):
        wrong=copy.deepcopy(env);aud='eunifi.finance';exp=expected.copy();now=int(time.time())
        if case=='signature':wrong['signature']='A'*86
        if case=='audience':aud='other'
        if case=='expired':now=env['header']['expires_at']
        if case=='entity':exp['entity_id']='wrong'
        if case=='content':wrong['statement']['content']['cash_flow']['closing']+=1;wrong['statement']['sha256']=fpna.sha(wrong['statement']['content'])
        with pytest.raises(Invalid):sx.verify(wrong,key.public_key(),exp,aud,now)
    js="""import {readSignedStatement} from './integrations/eunifi/signed-statement.mjs';import fs from 'node:fs';const {envelope,options}=JSON.parse(fs.readFileSync(0,'utf8'));const d=readSignedStatement(envelope,options);if(d.status!=='signature_verified_provisional')process.exit(1);let failed=false;try{readSignedStatement(envelope,{...options,audience:'wrong'})}catch{failed=true}if(!failed)process.exit(2);failed=false;try{readSignedStatement(envelope,{...options,now:envelope.header.expires_at})}catch{failed=true}if(!failed)process.exit(3);console.log('Signed Python/Node interchange PASS');"""
    payload=dict(envelope=env,options=dict(publicKeyPem=pem,organisationId=d['organisation_id'],entityId=d['entity_id'],instanceId=d['instance_id'],audience='eunifi.finance'));pr=subprocess.run(['node','--input-type=module','-e',js],input=json.dumps(payload),text=True,capture_output=True,timeout=10);assert pr.returncode==0,pr.stderr
    # A synthetic peer; inherited R10 tests separately prove isolated actual entity DBs.
    peer=copy.deepcopy(env['statement']);peer['content']['entity_id']='peer';peer['content']['instance_id']='synthetic-peer';peer['sha256']=fpna.sha(peer['content']);peer_key=Ed25519PrivateKey.generate();peer_pub=peer_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    trust=tmp_path/'trust.json';trust.write_text(json.dumps([dict(organisation_id=d['organisation_id'],entity_id='peer',instance_id='synthetic-peer',public_key_pem=peer_pub)]));monkeypatch.setenv('HCF_EXCHANGE_TRUST_FILE',str(trust));monkeypatch.setenv('HCF_EXCHANGE_RECEIVER_AUDIENCE','hcl.receiver')
    signed=sx.sign(peer,peer_key,'hcl.receiver');post('exchange/verified-import',dict(envelope=env),422)
    before=get('books?start=2026-11-01&end=2026-11-30')['balance_sheet'];imp=post('exchange/verified-import',dict(envelope=signed));assert imp['status']=='verified_provisional';assert post('exchange/verified-import',dict(envelope=signed))['status']=='duplicate_verified';assert get('books?start=2026-11-01&end=2026-11-30')['balance_sheet']==before
    revised=copy.deepcopy(peer);revised['content']['source_sha']='f'*64;revised['sha256']=fpna.sha(revised['content']);post('exchange/verified-import',dict(envelope=sx.sign(revised,peer_key,'hcl.receiver')),422)
    assert len(get('exchange/security')['imports'])==1
    # Explicit project DAG, including implicit parent-to-child completion edges.
    project=post('projects',dict(code='R19-DAG',name='Synthetic delivery',start='2026-11-01',end='2026-12-31',status='active',member_ids=[]))
    p2=post('projects',dict(code='R19-OTHER',name='Other project',start='2026-11-01',end='2026-12-31',status='active',member_ids=[]))
    def task(code,p=project,parent=None):return post('projects/tasks',dict(project_id=p['id'],code=code,title=code,start='2026-11-01',due='2026-12-31',parent_id=parent,estimate_minutes='0'))
    t1,t2,foreign=task('Prerequisite'),task('Dependent'),task('Foreign',p2);child=task('Subtask',parent=t1['id'])
    def deps(t,ts,expected=200):return post('projects/tasks/'+t['id']+'/dependencies',dict(dependency_ids=[x['id'] for x in ts],note='Synthetic sequencing'),expected)
    def move(t,status,expected=200):return post('projects/tasks/'+t['id']+'/status',dict(status=status,note='Synthetic work status'),expected)
    deps(t2,[t1]);deps(t1,[t2],422);deps(child,[t1],422);deps(t2,[foreign],422);deps(t2,[t2],422)
    move(t2,'in_progress',422);move(t2,'done',422);move(t1,'done',422);move(child,'done');move(t1,'done');move(t2,'in_progress');move(t1,'todo',422);move(t2,'blocked');move(t1,'todo');move(t2,'review',422)
    assert next(x for x in get('projects')['tasks'] if x['id']==t2['id'])['blocking_dependencies']==1
    move(t1,'done');move(t2,'done')
    # No live token, session cookie or OTP is exchanged; revocation includes pending challenges.
    pending=TestClient(a.app);code=start(pending);post('auth/logout-all',{});assert c.get('/api/session').status_code==401;assert pending.post('/api/auth/verify',json={'code':code}).status_code==401;assert mc.get('/api/session').status_code==200
