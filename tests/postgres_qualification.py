"""Explicit disposable PostgreSQL qualification. Never point at a real ledger.
Requires a dedicated EMPTY database named hcf_test_*; no destructive cleanup.
This file is intentionally excluded from the SQLite runner.
"""
import os,re,uuid,concurrent.futures
from sqlalchemy import create_engine,inspect,select,update,insert,delete
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
url=os.environ.get('HCF_TEST_POSTGRES_URL','')
if not url:raise SystemExit('Set HCF_TEST_POSTGRES_URL to an isolated empty hcf_test_* PostgreSQL database.')
u=make_url(url)
if u.drivername not in ('postgresql','postgresql+psycopg') or not re.fullmatch(r'hcf_test_[a-z0-9_]+',u.database or ''):raise SystemExit('Refusing non-disposable PostgreSQL database.')
u=u.set(drivername='postgresql+psycopg');e=create_engine(u)
with e.connect() as c:
    if inspect(c).get_table_names():raise SystemExit('Refusing a non-empty database.')
e.dispose()
# Explicit fixture only: never uses inherited production provider configuration.
os.environ.update(DATABASE_URL=u.render_as_string(hide_password=False),APP_ENV='development',AUTOMATION_ENABLED='0',SCHEDULER_ENABLED='0',RAZORPAY_TEST_ENABLED='0')
from store import tx,all_of,by_ref,journals,journal_lines,TENANT
from engine import Invalid
import books
now='2026-10-01';ref='postgres-concurrent-source'
def post_once(_):
    try:
        with tx() as c:books.post(c,'manual',ref,now,[books.line('1100',10000),books.line('3100',credit=10000)],'fixture@example.test','PostgreSQL concurrent posting fixture','financing')
        return 'posted'
    except Invalid:return 'duplicate'
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(post_once,range(4)))
assert results.count('posted')==1 and results.count('duplicate')==3,results
with tx() as c:
    assert len(all_of(c,'journal'))==1;j=by_ref(c,'journal',ref);report=books.statements(c,now,now);assert report['debits']==report['credits']==10000 and report['balance_sheet']['balanced']
for change in ['header','line','unsealed','unbalanced']:
    try:
        with tx() as c:
            if change=='header':c.execute(update(journals).where(journals.c.id==j['id']).values(total=5))
            elif change=='line':c.execute(delete(journal_lines).where(journal_lines.c.journal_id==j['id']))
            else:
                id=str(uuid.uuid4());c.execute(insert(journals).values(id=id,tenant=TENANT,ref=id,created=1,date=now,source='manual',total=100,actor='fixture',memo='test',flow='operating',sealed=False))
                if change=='unbalanced':
                    c.execute(insert(journal_lines),[dict(tenant=TENANT,journal_id=id,ordinal=0,account='1100',debit=100,credit=0),dict(tenant=TENANT,journal_id=id,ordinal=1,account='3100',debit=0,credit=99)]);c.execute(update(journals).where(journals.c.id==id).values(sealed=True))
        raise AssertionError('Database accepted '+change)
    except DBAPIError:pass
with tx() as c:assert len(all_of(c,'journal'))==1
print('PostgreSQL sealed ledger, duplicate concurrency, rollback and SQL guards PASS')
