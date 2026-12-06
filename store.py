import os, threading, time, uuid
import ledger
import instance
from engine import Invalid
from contextlib import contextmanager
from pathlib import Path
from sqlalchemy import create_engine, MetaData, Table, Column, String, Integer, BigInteger, JSON, LargeBinary, UniqueConstraint, select, insert, update, delete, text, event

meta=MetaData()
records=Table('finance_records',meta,Column('id',String(36),primary_key=True),Column('tenant',String(64),nullable=False),Column('kind',String(32),nullable=False),Column('ref',String(200),nullable=False),Column('data',JSON,nullable=False),Column('created',BigInteger,nullable=False),UniqueConstraint('tenant','kind','ref'))
blobs=Table('finance_blobs',meta,Column('id',String(36),primary_key=True),Column('tenant',String(64),nullable=False),Column('mime',String(100),nullable=False),Column('name',String(240),nullable=False),Column('data',LargeBinary,nullable=False))
security=Table('finance_security',meta,Column('key',String(200),primary_key=True),Column('data',JSON,nullable=False),Column('expiry',BigInteger,nullable=False))
INSTANCE=instance.configured()
TENANT=INSTANCE.tenant
binding_table=instance.define(meta)
journals,journal_lines,seal_domain,chart_accounts=ledger.define(meta)
url=os.getenv('DATABASE_URL','')
if url.startswith('postgres://'):url='postgresql+psycopg://'+url[len('postgres://'):]
elif url.startswith('postgresql://'):url='postgresql+psycopg://'+url[len('postgresql://'):]
if not url:
    if os.getenv('APP_ENV')=='staging': raise RuntimeError('Staging requires DATABASE_URL (PostgreSQL).')
    root=Path(os.getenv('DATA_DIR','./data'));root.mkdir(parents=True,exist_ok=True);url='sqlite:///'+str(root/'finance.db')
if os.getenv('APP_ENV')=='staging' and not url.startswith('postgresql+psycopg://'):raise RuntimeError('Staging requires PostgreSQL.')
engine=create_engine(url,pool_pre_ping=True,connect_args={'timeout':20,'check_same_thread':False} if url.startswith('sqlite') else {})
if engine.dialect.name=='sqlite':
    @event.listens_for(engine,'connect')
    def sqlite_pragmas(dbapi_connection,connection_record):
        cursor=dbapi_connection.cursor();cursor.execute('PRAGMA journal_mode=WAL');cursor.execute('PRAGMA foreign_keys=ON');cursor.execute('PRAGMA recursive_triggers=ON');cursor.close()
if engine.dialect.name not in ('sqlite','postgresql'):raise RuntimeError('Only SQLite development and PostgreSQL are supported.')
@contextmanager
def tx():
    with engine.connect() as c:
        try:
            if engine.dialect.name=='sqlite':c.exec_driver_sql('BEGIN IMMEDIATE')
            else:c.execute(text('SELECT pg_advisory_xact_lock(194852779)'))
            yield c;c.commit()
        except BaseException:c.rollback();raise

# Offline legacy migration is opt-in; regular startup fails closed on unconverted journals.
with tx() as c:
    install=instance.bind(c,meta,binding_table,security,INSTANCE)
    MIGRATED_JOURNALS=ledger.initialise(c,journals,journal_lines,seal_domain,chart_accounts,records,TENANT,os.getenv('HCF_LEDGER_OFFLINE_MIGRATION')=='1',install=install)

def all_of(c,kind):
    if kind=='journal':return ledger.read(c,journals,journal_lines,TENANT)
    return [{'id':r.id,'ref':r.ref,**r.data} for r in c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind).order_by(records.c.created,records.c.id)).mappings()]
def by_id(c,kind,id):
    if kind=='journal':return next(iter(ledger.read(c,journals,journal_lines,TENANT,id=id)),None) if id is not None else None
    r=c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.id==id)).mappings().first()
    return {'id':r.id,'ref':r.ref,**r.data} if r else None

def by_ref(c,kind,ref):
    if kind=='journal':return next(iter(ledger.read(c,journals,journal_lines,TENANT,ref=ref)),None) if ref is not None else None
    r=c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.ref==ref)).mappings().first();return {'id':r.id,'ref':r.ref,**r.data} if r else None

def add(c,kind,data,ref=None):
    id=str(uuid.uuid4());ref=ref or id
    if kind=='journal':return ledger.write(c,journals,journal_lines,TENANT,id,ref,int(time.time()*1000000),data)
    if {'id','ref'} & set(data):raise Invalid('Reserved record fields.')
    c.execute(insert(records).values(id=id,tenant=TENANT,kind=kind,ref=ref,data=data,created=int(time.time()*1000000)));return {'id':id,'ref':ref,**data}
def save(c,kind,row):
    if kind in ('journal','audit','cfo_snapshot','cfo_board_pack','verified_statement'):raise Invalid('Posted journals, audit records and sealed report evidence are immutable.')
    data={k:v for k,v in row.items() if k not in ('id','ref')};result=c.execute(update(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.id==row['id'],records.c.ref==row['ref']).values(data=data))
    if result.rowcount!=1:raise Invalid('Record not found or immutable reference changed.')
    return row

def blob(c,name,mime,data):
    id=str(uuid.uuid4());c.execute(insert(blobs).values(id=id,tenant=TENANT,name=name,mime=mime,data=data));return id

def get_blob(c,id):return c.execute(select(blobs).where(blobs.c.tenant==TENANT,blobs.c.id==id)).mappings().first()

def audit(c,actor,action,record):add(c,'audit',dict(actor=actor,action=action,record=record,at=int(time.time())))
def sec_get(c,k):
    r=c.execute(select(security).where(security.c.key==k)).mappings().first();return r.data if r and r.expiry>time.time() else None

def sec_set(c,k,d,ttl):
    c.execute(delete(security).where(security.c.key==k));c.execute(insert(security).values(key=k,data=d,expiry=int(time.time()+ttl)))

def sec_del(c,k):c.execute(delete(security).where(security.c.key==k))
