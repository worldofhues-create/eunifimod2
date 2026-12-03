"""Process/database isolation and safe R09 adoption. No external provider calls."""
import os,sys,uuid,json,sqlite3,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ALLOW={'PATH','HOME','LANG','LC_ALL','LC_CTYPE','SYSTEMROOT','WINDIR','TMP','TEMP','TMPDIR','LD_LIBRARY_PATH','DYLD_LIBRARY_PATH','SSL_CERT_FILE','SSL_CERT_DIR','VIRTUAL_ENV'}
BASE={k:v for k,v in os.environ.items() if k in ALLOW};BASE.update(PYTHONPATH=str(ROOT),APP_ENV='development',COOKIE_SECURE='0',AUTOMATION_ENABLED='0',SCHEDULER_ENABLED='0',AUTO_ISSUE_ENABLED='0',WORKFORCE_AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0',ALLOW_AI_CONTRACTS='0',RAZORPAY_TEST_ENABLED='0',TZ_NAME='Asia/Kolkata')

def config(tmp,org,entity,series,host):return {**BASE,'DATA_DIR':str(tmp),'HCF_ORG_ID':org,'HCF_ENTITY_ID':entity,'HCF_INSTANCE_ID':str(uuid.uuid4()),'HCF_DOCUMENT_SERIES':series,'PUBLIC_ORIGIN':'http://'+host}
def run(env,*args,ok=True,match=None):
    p=subprocess.run([sys.executable,*args],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=25)
    assert (p.returncode==0)==ok,p.stdout
    if match:assert match in p.stdout,p.stdout
    return p.stdout

def test_dedicated_entities(tmp_path):
    a=config(tmp_path/'a','hue-cycle-labs','studio-a','HCLA','a.example.test');b=config(tmp_path/'b','hue-cycle-labs','studio-b','HCLB','b.example.test')
    run(a,'-c','import store',ok=False,match='Entity not provisioned')
    for e in (a,b):run(e,'provision_entity.py','--apply',match='"status": "bound"');run(e,'-c','import store')
    run(a,'provision_entity.py','--apply',match='"status": "bound"')
    x=tmp_path/'a-fixture.json';y=tmp_path/'b-fixture.json'
    run(a,'tests/instance_fixture.py','first','unused',str(x),match='workflow: invoice')
    run(b,'tests/instance_fixture.py','second',str(x),str(y),match='workflow: invoice')
    # Connection-string mix-up, wrong UUID, wrong series, wrong origin, and implicit legacy fallback.
    for wrong in ({**b,'DATA_DIR':a['DATA_DIR']},{**a,'HCF_INSTANCE_ID':str(uuid.uuid4())},{**a,'HCF_DOCUMENT_SERIES':'OTHER'},{**a,'PUBLIC_ORIGIN':'http://wrong.example.test'},{**BASE,'DATA_DIR':a['DATA_DIR']}):
        run(wrong,'-c','import store',ok=False,match='binding mismatch')
    run({**b,'DATA_DIR':a['DATA_DIR']},'provision_entity.py','--apply',ok=False,match='empty database')
    run({**a,'APP_ENV':'production'},'-c','import store',ok=False,match='not commissioned')
    run({**a,'APP_ENV':'staging','PUBLIC_ORIGIN':'https://a.example.test','COOKIE_SECURE':'1','SESSION_KEY':'a'*64},'-c','import store',ok=False,match='requires DATABASE_URL')
    # A missing guard must fail startup, not silently recreate itself with runtime credentials.
    db=Path(b['DATA_DIR'])/'finance.db'
    with sqlite3.connect(db) as c:c.execute('DROP TRIGGER hcf_journal_seal_guard')
    run(b,'-c','import store',ok=False,match='guards missing')
    run(b,'provision_entity.py','--apply');run(b,'-c','import store')
    # Instance A still holds its own exact receivable and invoice, unaffected by B.
    check='from store import tx,all_of,INSTANCE; import books; from datetime import date;\nwith tx() as c:\n assert len(all_of(c,"invoice"))==1; assert all_of(c,"invoice")[0]["balance"]==660000; assert books.statements(c,"2026-01-01",date.today().isoformat())["balance_sheet"]["balanced"]\nprint("preserved")'
    run(a,'-c',check,match='preserved')

def test_legacy_binding_adoption(tmp_path):
    d=tmp_path/'legacy';legacy={**BASE,'DATA_DIR':str(d)}
    create='from store import tx,add,sec_set; import books;\nwith tx() as c:\n add(c,"client",{"name":"Legacy source retained"},"legacy-client"); books.post(c,"manual","LEGACY-1","2026-10-01",[books.line("1100",10000),books.line("3100",credit=10000)],"fixture@example.test","Legacy journal","financing"); sec_set(c,"old-session",{"fixture":1},3600)'
    run(legacy,'-c',create)
    db=d/'finance.db'
    # R09 data shape: remove only the new marker and entity triggers from this disposable fixture.
    with sqlite3.connect(db) as c:
        old=c.execute("SELECT id,ref,total FROM finance_journals").fetchone();client=c.execute("SELECT id,ref,data FROM finance_records WHERE kind='client'").fetchone()
        triggers=c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND (name LIKE 'hcf_instance_%' OR name LIKE 'hcf_entity_%')").fetchall()
        for (name,) in triggers:c.execute('DROP TRIGGER '+name)
        c.execute('DROP TABLE finance_instance')
    a=config(d,'hue-cycle-labs','primary','HCL','primary.example.test');foreign=config(d,'other-org','primary','ABC','other.example.test')
    run(a,'-c','import store',ok=False,match='not provisioned')
    run(a,'provision_entity.py','--apply',ok=False,match='empty database')
    run(foreign,'provision_entity.py','--apply','--adopt-legacy',ok=False,match='original Hue Cycle')
    run(a,'provision_entity.py','--apply','--adopt-legacy',match='"status": "bound"')
    run(a,'provision_entity.py','--apply','--adopt-legacy')
    with sqlite3.connect(db) as c:
        assert c.execute('SELECT id,ref,total FROM finance_journals').fetchone()==old
        assert c.execute("SELECT id,ref,data FROM finance_records WHERE kind='client'").fetchone()==client
        assert c.execute('SELECT count(*) FROM finance_security').fetchone()[0]==0
        assert c.execute('SELECT instance_id FROM finance_instance').fetchone()[0]==a['HCF_INSTANCE_ID']
    run(legacy,'-c','import store',ok=False,match='binding mismatch');run(a,'-c','import store')
    # Existing auto-bound legacy R10 instance adoption also preserves its data.
    d2=tmp_path/'auto';run({**BASE,'DATA_DIR':str(d2)},'-c',create)
    b=config(d2,'hue-cycle-labs','primary','HCL','primary2.example.test');run(b,'provision_entity.py','--apply','--adopt-legacy')
    with sqlite3.connect(d2/'finance.db') as c:assert c.execute('SELECT total FROM finance_journals').fetchone()[0]==10000 and c.execute('SELECT count(*) FROM finance_security').fetchone()[0]==0

def test_mixed_database_rejected(tmp_path):
    db=tmp_path/'finance.db'
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE finance_records (id VARCHAR(36) PRIMARY KEY,tenant VARCHAR(64) NOT NULL,kind VARCHAR(32) NOT NULL,ref VARCHAR(200) NOT NULL,data JSON NOT NULL,created BIGINT NOT NULL,UNIQUE(tenant,kind,ref))')
        c.execute("INSERT INTO finance_records VALUES ('foreign','not-hue','client','foreign','{}',1)")
    run({**BASE,'DATA_DIR':str(tmp_path)},'-c','import store',ok=False,match='another entity')
    with sqlite3.connect(db) as c:assert not c.execute("SELECT name FROM sqlite_master WHERE name='finance_instance'").fetchone()

def test_backup_restore_entity_binding(tmp_path):
    a=config(tmp_path/'source','hue-cycle-labs','backup','HCB','backup.example.test');run(a,'provision_entity.py','--apply')
    run(a,'-c','from store import tx,add,sec_set,blob; import books;\nwith tx() as c:\n add(c,"client",{"name":"Private synthetic customer"},"test"); blob(c,"test.txt","text/plain",b"fixture"); sec_set(c,"old-token",{"email":"fixture@example.test"},3600); books.post(c,"manual","BACKUP","2026-10-01",[books.line("1100",50000),books.line("3100",credit=50000)],"fixture@example.test","Backup fixture","financing")')
    db=Path(a['DATA_DIR'])/'finance.db';bundle=tmp_path/'bundle';restored=tmp_path/'restored'
    run(a,'offline_snapshot.py','backup','--source',str(db),'--bundle',str(bundle),match='"status": "verified"')
    run(a,'offline_snapshot.py','verify','--bundle',str(bundle));run(a,'offline_snapshot.py','restore','--bundle',str(bundle),'--restore-dir',str(restored))
    run(a,'offline_snapshot.py','restore','--bundle',str(bundle),'--restore-dir',str(restored),ok=False,match='File exists')
    wrong=config(tmp_path/'other','another-org','other','OTHER','other.example.test')
    run(wrong,'offline_snapshot.py','restore','--bundle',str(bundle),'--restore-dir',str(tmp_path/'wrong'),ok=False,match='does not match')
    run({**a,'DATA_DIR':str(restored)},'-c','import store; import books;\nwith store.tx() as c:\n assert len(store.all_of(c,"client"))==1; assert books.statements(c,"2026-10-01","2026-10-31")["cash_flow"]["closing"]==50000; assert store.sec_get(c,"old-token") is None')
    with sqlite3.connect(db) as c:assert c.execute('SELECT count(*) FROM finance_security').fetchone()[0]==1
    with sqlite3.connect(restored/'finance.db') as c:assert c.execute('SELECT count(*) FROM finance_security').fetchone()[0]==0;assert c.execute('SELECT data FROM finance_blobs').fetchone()[0]==b'fixture'
    with (bundle/'snapshot.sqlite3').open('ab') as f:f.write(b'tampered')
    run(a,'offline_snapshot.py','verify','--bundle',str(bundle),ok=False,match='checksum mismatch')
