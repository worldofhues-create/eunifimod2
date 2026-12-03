"""Opt-in, disposable PostgreSQL target for the inherited regression fixtures.
Normal verification ignores this variable. Never use on real financial data.
"""
import os,re
from sqlalchemy import create_engine,inspect
from sqlalchemy.engine import make_url

def configure():
    raw=os.getenv('HCF_TEST_APP_DATABASE_URL')
    if not raw:return
    u=make_url(raw)
    if u.drivername not in ('postgresql','postgresql+psycopg') or not re.fullmatch(r'hcf_test_[a-z0-9_]+',u.database or ''):raise RuntimeError('Refusing non-disposable fixture database.')
    u=u.set(drivername='postgresql+psycopg');e=create_engine(u)
    try:
        with e.connect() as c:
            if inspect(c).get_table_names():raise RuntimeError('PostgreSQL application fixture must start empty.')
    finally:e.dispose()
    os.environ['DATABASE_URL']=u.render_as_string(hide_password=False)
