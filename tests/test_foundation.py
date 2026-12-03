import os,tempfile,hashlib,re,subprocess,sys,json,sqlite3,uuid
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='a'*64,ADMIN_EMAIL='owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',TZ_NAME='Asia/Kolkata')
os.environ.pop('DATABASE_URL',None);os.environ.pop('HCF_LEDGER_OFFLINE_MIGRATION',None);os.environ.pop('JOURNAL_APPROVAL_REQUIRED',None)
pw='synthetic-owner-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import pytest
from sqlalchemy import select,insert,update,delete,func,text
from sqlalchemy.exc import IntegrityError,DBAPIError
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from store import tx,all_of,by_ref,add,records,journals,journal_lines,TENANT
import app as a,books


def test_named_authority_and_database_seal(monkeypatch):
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args));now=a.today().isoformat()
    def sign(client,addr,secret):
        r=client.post('/api/auth/start',json={'email':addr,'password':secret});assert r.status_code==200,r.text;assert sent[-1][0]==addr
        code=re.search(r'\b(\d{6})\b',sent[-1][2]).group(1);r=client.post('/api/auth/verify',json={'code':code});assert r.status_code==200,r.text
        return {'X-CSRF-Token':client.get('/api/session').json()['csrf']}
    owner=TestClient(a.app);h=sign(owner,a.ADMIN,pw);assert owner.get('/api/session').json()['role']=='owner'
    def post(client,headers,path,data,expected=200):
        r=client.post('/api/'+path,headers=headers,json=data);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
    def invite(role):
        p=post(owner,h,'identity/staff',dict(name='Synthetic '+role,email=role+'@example.test',role=role,confirm=True));assert 'password_hash' not in p['staff'];return p
    maker=invite('finance_maker');reviewer=invite('finance_reviewer');admin=invite('administrator');assert 'temporary_password' not in str(owner.get('/api/identity/staff').json());assert 'password_hash' not in str(owner.get('/api/identity/staff').json())
    post(owner,h,'governance/enable',{'confirm':True},422)
    def enroll(p):
        addr=p['staff']['email'];c=TestClient(a.app);secret=p['temporary_password'];header=sign(c,addr,secret)
        assert c.get('/api/books',params={'start':now,'end':now}).status_code==403;assert c.get('/api/state').status_code==403
        assert c.get('/',follow_redirects=False).headers['location']=='/control';assert c.get('/control').status_code==200
        new='personal-synthetic-'+p['staff']['role'];post(c,header,'identity/password',{'current_password':secret,'password':new});assert c.get('/api/session').status_code==401
        assert c.post('/api/auth/start',json={'email':addr,'password':secret}).status_code==401
        header=sign(c,addr,new);assert c.get('/api/session').json()['role']==p['staff']['role'];return c,header
    m,mh=enroll(maker);r,rh=enroll(reviewer);ad,ah=enroll(admin)
    assert ad.get('/api/state').status_code==200;assert ad.get('/api/identity/staff').status_code==403
    for scoped,header in [(m,mh),(r,rh)]:
        assert scoped.get('/api/state').status_code==403;assert scoped.get('/api/files/unknown').status_code==403;assert scoped.get('/api/operations').status_code==403
        post(scoped,header,'clients',{},403);post(scoped,header,'identity/staff',{},403)
    post(owner,h,'governance/enable',{'confirm':True});assert owner.get('/api/governance').json()['approval_required']
    j=dict(date=now,reference='GOV-1',memo='Verified synthetic capital',flow='financing',confirm=True,lines=[{'account':'1100','debit':'1000'},{'account':'3100','credit':'1000'}])
    post(owner,h,'books/journal',j,422);post(ad,ah,'books/journal',j,422);post(m,mh,'books/journal',j,403);post(r,rh,'governance/proposals',j,403)
    post(m,mh,'governance/proposals',{**j,'lines':[{'account':'1100','debit':'1'},{'account':'3100','credit':'2'}]},422)
    p=post(m,mh,'governance/proposals',j);post(m,mh,'governance/proposals',j,422)
    with tx() as c:assert by_ref(c,'journal','manual:GOV-1') is None
    post(m,mh,'governance/proposals/'+p['id']+'/decision',{'confirm':True,'decision':'approve','reason':'Self approval'},403)
    post(r,rh,'governance/proposals/'+p['id']+'/decision',{'confirm':True,'decision':'approve','reason':'Verified independently'});post(r,rh,'governance/proposals/'+p['id']+'/decision',{'confirm':True,'decision':'approve','reason':'Duplicate'},422)
    op=post(owner,h,'governance/proposals',{**j,'reference':'GOV-2'});post(owner,h,'governance/proposals/'+op['id']+'/decision',{'confirm':True,'decision':'approve','reason':'Self approval'},403);post(r,rh,'governance/proposals/'+op['id']+'/decision',{'confirm':True,'decision':'reject','reason':'No additional evidence'})
    with tx() as c:
        posted=by_ref(c,'journal','manual:GOV-1');assert posted['total']==100000 and posted['actor']==reviewer['staff']['email'];assert not by_ref(c,'journal','manual:GOV-2');assert not c.execute(select(records).where(records.c.kind=='journal')).first()
    post(owner,h,'books/reverse',dict(journal_id=posted['id'],date=now,reason='Reversal',confirm=True),422)
    rev=post(m,mh,'governance/proposals',dict(type='reversal',journal_id=posted['id'],date=now,memo='Reviewed reversal',confirm=True));post(r,rh,'governance/proposals/'+rev['id']+'/decision',{'confirm':True,'decision':'approve','reason':'Independent review'})
    from datetime import date,timedelta
    last=(date.fromisoformat(now).replace(day=1)-timedelta(days=1)).isoformat()
    prior=post(m,mh,'governance/proposals',{**j,'date':last,'reference':'GOV-CLOSE'})
    review=owner.get('/api/controls/close',params={'month':last[:7]}).json();assert any('Independent journal review' in x for x in review['blockers'])
    post(owner,h,'controls/close',{'month':last[:7],'note':'Review pending proposal','confirm':True},422)
    post(r,rh,'governance/proposals/'+prior['id']+'/decision',{'confirm':True,'decision':'reject','reason':'Close review rejection'})
    report=r.get('/api/books',params={'start':now,'end':now}).json();assert report['debits']==report['credits']==200000 and report['balance_sheet']['balanced'];assert report['cash_flow']['closing']==0
    # SQL-level guards, including tampering and direct unbalanced seal attempts.
    with pytest.raises(DBAPIError):
        with tx() as c:c.execute(update(journals).where(journals.c.id==posted['id']).values(total=9))
    with pytest.raises(DBAPIError):
        with tx() as c:c.execute(delete(journal_lines).where(journal_lines.c.journal_id==posted['id']))
    with pytest.raises(DBAPIError):
        with tx() as c:c.execute(insert(journal_lines).values(tenant=TENANT,journal_id=posted['id'],ordinal=8,account='1100',debit=100,credit=0))
    def header(c,id):c.execute(insert(journals).values(id=id,tenant=TENANT,ref=id,created=1,date=now,source='manual',total=100,actor='synthetic',memo='test',flow='operating',sealed=False))
    def line(c,id,i,account,d,cr):c.execute(insert(journal_lines).values(tenant=TENANT,journal_id=id,ordinal=i,account=account,debit=d,credit=cr))
    for mode in ['unbalanced','unsealed','unknown']+(['fractional'] if a.engine.dialect.name=='sqlite' else []):
        id=str(uuid.uuid4())
        with pytest.raises(DBAPIError):
            with tx() as c:
                header(c,id)
                if mode=='unsealed':continue
                line(c,id,0,'1100' if mode!='unknown' else 'not-known',100 if mode!='fractional' else 100.5,0);line(c,id,1,'3100',0,99 if mode=='unbalanced' else 100);c.execute(update(journals).where(journals.c.id==id).values(sealed=True))
        with tx() as c:assert not c.execute(select(journals.c.id).where(journals.c.id==id)).first()
    with pytest.raises(DBAPIError):
        with tx() as c:c.execute(update(records).where(records.c.kind=='audit').values(ref='tampered'))
    # Reset invalidates all old sessions and pending challenges.
    post(owner,h,'identity/staff/'+maker['staff']['id']+'/access',dict(confirm=True,action='revoke'));assert m.get('/api/session').status_code==401
    with tx() as c:assert len(all_of(c,'journal'))==2


@pytest.mark.skipif(bool(os.getenv('HCF_TEST_APP_DATABASE_URL')),reason='Legacy raw SQLite conversion is qualified separately')
def test_offline_legacy_migration(tmp_path):
    # Create exact legacy tables and two journals, one invalid, without importing R09 store.
    db=tmp_path/'finance.db';raw=sqlite3.connect(db);raw.execute('CREATE TABLE finance_records (id VARCHAR(36) PRIMARY KEY, tenant VARCHAR(64) NOT NULL, kind VARCHAR(32) NOT NULL, ref VARCHAR(200) NOT NULL, data JSON NOT NULL, created BIGINT NOT NULL, UNIQUE(tenant,kind,ref))')
    data=dict(source='manual',date='2026-10-01',total=1000,actor='legacy@example.test',memo='Original verified entry',flow='financing',reversal_of=None,lines=[books.line('1100',1000),books.line('3100',credit=1000)])
    raw.execute('INSERT INTO finance_records VALUES(?,?,?,?,?,?)',('legacy-id',TENANT,'journal','manual:LEGACY',json.dumps(data),10));raw.commit();raw.close()
    env={**os.environ,'DATA_DIR':str(tmp_path)};env.pop('HCF_LEDGER_OFFLINE_MIGRATION',None)
    def run(*args):return subprocess.run([sys.executable,*args],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=12)
    r=run('-c','import store');assert r.returncode!=0 and 'offline migration' in r.stdout,r.stdout
    r=run('migrate_ledger.py','--apply');assert r.returncode==0 and 'Migrated 1 journal' in r.stdout,r.stdout
    r=run('migrate_ledger.py','--apply');assert r.returncode==0 and 'Migrated 0 journal' in r.stdout,r.stdout
    r=run('-c','import store,json;\nwith store.tx() as c: print(json.dumps(store.all_of(c,"journal")))');assert r.returncode==0,r.stdout
    assert json.loads(r.stdout)==[{'id':'legacy-id','ref':'manual:LEGACY',**data}]
    raw=sqlite3.connect(db);assert raw.execute("SELECT count(*) FROM finance_records WHERE kind='journal'").fetchone()[0]==1;raw.close()
