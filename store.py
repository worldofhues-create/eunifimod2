import os, threading, time, uuid
from contextlib import contextmanager
from pathlib import Path
from sqlalchemy import create_engine, MetaData, Table, Column, String, Integer, BigInteger, JSON, LargeBinary, UniqueConstraint, select, insert, update, delete, text, event

meta=MetaData()
records=Table('finance_records',meta,Column('id',String(36),primary_key=True),Column('tenant',String(64),nullable=False),Column('kind',String(32),nullable=False),Column('ref',String(200),nullable=False),Column('data',JSON,nullable=False),Column('created',BigInteger,nullable=False),UniqueConstraint('tenant','kind','ref'))
blobs=Table('finance_blobs',meta,Column('id',String(36),primary_key=True),Column('tenant',String(64),nullable=False),Column('mime',String(100),nullable=False),Column('name',String(240),nullable=False),Column('data',LargeBinary,nullable=False))
security=Table('finance_security',meta,Column('key',String(200),primary_key=True),Column('data',JSON,nullable=False),Column('expiry',BigInteger,nullable=False))
TENANT='hue-cycle-labs'
url=os.getenv('DATABASE_URL','')
if url.startswith('postgres://'):url='postgresql+psycopg://'+url[len('postgres://'):]
elif url.startswith('postgresql://'):url='postgresql+psycopg://'+url[len('postgresql://'):]
if not url:
    if os.getenv('APP_ENV')=='production': raise RuntimeError('Production requires DATABASE_URL (PostgreSQL).')
    root=Path(os.getenv('DATA_DIR','./data'));root.mkdir(parents=True,exist_ok=True);url='sqlite:///'+str(root/'finance.db')
engine=create_engine(url,pool_pre_ping=True,connect_args={'timeout':20,'check_same_thread':False} if url.startswith('sqlite') else {})
if engine.dialect.name=='sqlite':
    @event.listens_for(engine,'connect')
    def sqlite_pragmas(dbapi_connection,connection_record):
        cursor=dbapi_connection.cursor();cursor.execute('PRAGMA journal_mode=WAL');cursor.execute('PRAGMA foreign_keys=ON');cursor.close()
meta.create_all(engine)
@contextmanager
def tx():
    with engine.connect() as c:
        try:
            if engine.dialect.name=='sqlite':c.exec_driver_sql('BEGIN IMMEDIATE')
            else:c.execute(text('SELECT pg_advisory_xact_lock(194852779)'))
            yield c;c.commit()
        except BaseException:c.rollback();raise

def all_of(c,kind):return [{'id':r.id,'ref':r.ref,**r.data} for r in c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind).order_by(records.c.created,records.c.id)).mappings()]
def by_id(c,kind,id):
    r=c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.id==id)).mappings().first()
    return {'id':r.id,'ref':r.ref,**r.data} if r else None

def by_ref(c,kind,ref):
    r=c.execute(select(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.ref==ref)).mappings().first();return {'id':r.id,'ref':r.ref,**r.data} if r else None

def add(c,kind,data,ref=None):
    id=str(uuid.uuid4());ref=ref or id;c.execute(insert(records).values(id=id,tenant=TENANT,kind=kind,ref=ref,data=data,created=int(time.time()*1000000)));return {'id':id,'ref':ref,**data}
def save(c,kind,row):
    data={k:v for k,v in row.items() if k not in ('id','ref')};c.execute(update(records).where(records.c.tenant==TENANT,records.c.kind==kind,records.c.id==row['id']).values(data=data));return row

def blob(c,name,mime,data):
    id=str(uuid.uuid4());c.execute(insert(blobs).values(id=id,tenant=TENANT,name=name,mime=mime,data=data));return id

def get_blob(c,id):return c.execute(select(blobs).where(blobs.c.tenant==TENANT,blobs.c.id==id)).mappings().first()

def audit(c,actor,action,record):add(c,'audit',dict(actor=actor,action=action,record=record,at=int(time.time())))
def sec_get(c,k):
    r=c.execute(select(security).where(security.c.key==k)).mappings().first();return r.data if r and r.expiry>time.time() else None

def sec_set(c,k,d,ttl):
    c.execute(delete(security).where(security.c.key==k));c.execute(insert(security).values(key=k,data=d,expiry=int(time.time()+ttl)))

def sec_del(c,k):c.execute(delete(security).where(security.c.key==k))
