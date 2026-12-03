"""Relational, append-only journal storage. Compatible with the R08 journal API.
A journal is visible only after sealing; the database validates both totals at seal.
Legacy JSON entries are archived, not erased. No financial reconstruction is inferred.
"""
from collections import defaultdict
from sqlalchemy import (Table, Column, String, BigInteger, Integer, Boolean, Text, JSON,
    UniqueConstraint, CheckConstraint, ForeignKeyConstraint, Index, select, insert, update, text)
from engine import Invalid
from chart import CHART

MAX_INT=2**63-1

def define(meta):
    domain=Table('finance_journal_seal_domain',meta,Column('sealed',Boolean,primary_key=True),CheckConstraint('sealed = TRUE'))
    chart=Table('finance_chart_accounts',meta,Column('tenant',String(64),primary_key=True),Column('account',String(20),primary_key=True),Column('name',String(200),nullable=False),Column('type',String(20),nullable=False),Column('group_name',String(20),nullable=False))
    h=Table('finance_journals',meta,
        Column('id',String(36),primary_key=True),Column('tenant',String(64),nullable=False),
        Column('ref',String(200),nullable=False),Column('created',BigInteger,nullable=False),
        Column('date',String(10),nullable=False),Column('source',String(40),nullable=False),
        Column('total',BigInteger,nullable=False),Column('actor',String(254),nullable=False),
        Column('memo',Text,nullable=False),Column('flow',String(12),nullable=False),
        Column('reversal_of',String(36)),Column('sealed',Boolean,nullable=False),
        UniqueConstraint('tenant','ref'),UniqueConstraint('tenant','id'),
        ForeignKeyConstraint(['sealed'],['finance_journal_seal_domain.sealed'],deferrable=True,initially='DEFERRED'),
        CheckConstraint('total > 0'),CheckConstraint("flow IN ('operating','investing','financing','transfer')"))
    l=Table('finance_journal_lines',meta,
        Column('tenant',String(64),primary_key=True),Column('journal_id',String(36),primary_key=True),
        Column('ordinal',Integer,primary_key=True),Column('account',String(20),nullable=False),
        Column('debit',BigInteger,nullable=False),Column('credit',BigInteger,nullable=False),Column('party',String(200)),
        ForeignKeyConstraint(['tenant','journal_id'],['finance_journals.tenant','finance_journals.id']),
        ForeignKeyConstraint(['tenant','account'],['finance_chart_accounts.tenant','finance_chart_accounts.account']),
        CheckConstraint("account NOT IN ('1200','2200','1210','2400','2100','2220') OR (party IS NOT NULL AND length(party)>0)"),
        CheckConstraint('ordinal >= 0 AND ordinal < 100'),
        CheckConstraint('(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)'))
    Index('ix_finance_journal_period',h.c.tenant,h.c.date,h.c.created)
    Index('ix_finance_line_account',l.c.tenant,l.c.account,l.c.party)
    return h,l,domain,chart

# Database guard: only transition from draft header to sealed header; lines cannot be
# added after sealing, and neither lines nor sealed headers may be edited or deleted.
SQLITE=[
"""CREATE TRIGGER IF NOT EXISTS hcf_journal_insert_guard BEFORE INSERT ON finance_journals
WHEN NEW.sealed != 0 OR typeof(NEW.total)!='integer' OR typeof(NEW.created)!='integer' BEGIN SELECT RAISE(ABORT,'journal must begin unsealed'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_journal_seal_guard BEFORE UPDATE ON finance_journals
WHEN OLD.sealed != 0 OR NEW.sealed != 1 OR NEW.id IS NOT OLD.id OR NEW.tenant IS NOT OLD.tenant
OR NEW.ref IS NOT OLD.ref OR NEW.created IS NOT OLD.created OR NEW.date IS NOT OLD.date
OR NEW.source IS NOT OLD.source OR NEW.total IS NOT OLD.total OR NEW.actor IS NOT OLD.actor
OR NEW.memo IS NOT OLD.memo OR NEW.flow IS NOT OLD.flow OR NEW.reversal_of IS NOT OLD.reversal_of
OR (SELECT count(*) FROM finance_journal_lines WHERE tenant=OLD.tenant AND journal_id=OLD.id) NOT BETWEEN 2 AND 100
OR COALESCE((SELECT sum(debit) FROM finance_journal_lines WHERE tenant=OLD.tenant AND journal_id=OLD.id),0) != OLD.total
OR COALESCE((SELECT sum(credit) FROM finance_journal_lines WHERE tenant=OLD.tenant AND journal_id=OLD.id),0) != OLD.total
BEGIN SELECT RAISE(ABORT,'invalid journal seal'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_journal_delete_guard BEFORE DELETE ON finance_journals BEGIN SELECT RAISE(ABORT,'immutable journal'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_line_insert_guard BEFORE INSERT ON finance_journal_lines
WHEN typeof(NEW.debit)!='integer' OR typeof(NEW.credit)!='integer' OR typeof(NEW.ordinal)!='integer' OR NOT EXISTS(SELECT 1 FROM finance_journals WHERE tenant=NEW.tenant AND id=NEW.journal_id AND sealed=0)
BEGIN SELECT RAISE(ABORT,'journal not open'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_line_update_guard BEFORE UPDATE ON finance_journal_lines BEGIN SELECT RAISE(ABORT,'immutable journal line'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_line_delete_guard BEFORE DELETE ON finance_journal_lines BEGIN SELECT RAISE(ABORT,'immutable journal line'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_legacy_journal_insert_guard BEFORE INSERT ON finance_records WHEN NEW.kind='journal' BEGIN SELECT RAISE(ABORT,'legacy ledger is archived'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_legacy_audit_update_guard BEFORE UPDATE ON finance_records WHEN OLD.kind IN ('journal','audit') OR NEW.kind IN ('journal','audit') BEGIN SELECT RAISE(ABORT,'immutable record'); END""",
"""CREATE TRIGGER IF NOT EXISTS hcf_legacy_audit_delete_guard BEFORE DELETE ON finance_records WHEN OLD.kind IN ('journal','audit') BEGIN SELECT RAISE(ABORT,'immutable record'); END"""
]
POSTGRES=[
"""CREATE OR REPLACE FUNCTION hcf_header_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE n bigint; d numeric; cr numeric;
BEGIN
IF TG_OP='DELETE' THEN RAISE EXCEPTION 'immutable journal'; END IF;
IF TG_OP='INSERT' THEN IF NEW.sealed THEN RAISE EXCEPTION 'journal must begin unsealed'; END IF; RETURN NEW; END IF;
IF OLD.sealed OR NOT NEW.sealed OR (to_jsonb(NEW)-'sealed') IS DISTINCT FROM (to_jsonb(OLD)-'sealed') THEN RAISE EXCEPTION 'immutable journal header'; END IF;
SELECT count(*),COALESCE(sum(debit),0),COALESCE(sum(credit),0) INTO n,d,cr FROM finance_journal_lines WHERE tenant=OLD.tenant AND journal_id=OLD.id;
IF n NOT BETWEEN 2 AND 100 OR d<>OLD.total OR cr<>OLD.total THEN RAISE EXCEPTION 'invalid journal seal'; END IF;
RETURN NEW;
END; $$""",
"""CREATE OR REPLACE FUNCTION hcf_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE is_sealed boolean;
BEGIN
IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'immutable journal line'; END IF;
SELECT sealed INTO is_sealed FROM finance_journals WHERE tenant=NEW.tenant AND id=NEW.journal_id FOR UPDATE;
IF NOT FOUND OR is_sealed THEN RAISE EXCEPTION 'journal not open'; END IF;
RETURN NEW;
END; $$""",
"""CREATE OR REPLACE FUNCTION hcf_archive_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
IF TG_OP='INSERT' THEN IF NEW.kind='journal' THEN RAISE EXCEPTION 'legacy ledger is archived'; END IF; RETURN NEW; END IF;
IF OLD.kind IN ('journal','audit') THEN RAISE EXCEPTION 'immutable record'; END IF;
IF TG_OP='UPDATE' THEN IF NEW.kind IN ('journal','audit') THEN RAISE EXCEPTION 'immutable record'; END IF; RETURN NEW; END IF;
RETURN OLD;
END; $$""",
"DROP TRIGGER IF EXISTS hcf_header_guard ON finance_journals",
"CREATE TRIGGER hcf_header_guard BEFORE INSERT OR UPDATE OR DELETE ON finance_journals FOR EACH ROW EXECUTE FUNCTION hcf_header_guard()",
"DROP TRIGGER IF EXISTS hcf_line_guard ON finance_journal_lines",
"CREATE TRIGGER hcf_line_guard BEFORE INSERT OR UPDATE OR DELETE ON finance_journal_lines FOR EACH ROW EXECUTE FUNCTION hcf_line_guard()",
"DROP TRIGGER IF EXISTS hcf_archive_guard ON finance_records",
"CREATE TRIGGER hcf_archive_guard BEFORE INSERT OR UPDATE OR DELETE ON finance_records FOR EACH ROW EXECUTE FUNCTION hcf_archive_guard()"
]

FIELDS=('source','date','total','actor','memo','flow','reversal_of')

def validate(data):
    from datetime import date
    if set(data)!=set(FIELDS)|{'lines'}:raise Invalid('Unexpected journal fields; review legacy schema before migration.')
    try:
        if date.fromisoformat(data['date']).isoformat()!=data['date']:raise ValueError()
    except (ValueError,TypeError):raise Invalid('Invalid journal date.')
    ls=data['lines'];total=data['total']
    if not isinstance(ls,list) or not 2<=len(ls)<=100 or type(total)!=int or not 0<total<=MAX_INT:raise Invalid('Invalid journal shape or amount.')
    for v in ls:
        if not isinstance(v,dict) or set(v)!={'account','debit','credit','party'}:raise Invalid('Invalid journal line fields.')
        d,cr=v['debit'],v['credit']
        if type(d)!=int or type(cr)!=int or min(d,cr)<0 or max(d,cr)>MAX_INT or (d>0)==(cr>0):raise Invalid('Invalid journal line amount.')
        if not isinstance(v['account'],str) or v['account'] not in CHART:raise Invalid('Invalid journal account.')
        if v['account'] in ('1200','2200','1210','2400','2100','2220') and not v['party']:raise Invalid('Control account requires counterparty.')
        if v['party'] is not None and (not isinstance(v['party'],str) or len(v['party'])>200):raise Invalid('Invalid journal party.')
    if sum(x['debit'] for x in ls)!=total or sum(x['credit'] for x in ls)!=total:raise Invalid('Unbalanced journal.')

def write(c,h,l,tenant,id,ref,created,data):
    validate(data)
    c.execute(insert(h).values(id=id,tenant=tenant,ref=ref,created=created,sealed=False,**{k:data[k] for k in FIELDS}))
    c.execute(insert(l),[dict(tenant=tenant,journal_id=id,ordinal=i,**v) for i,v in enumerate(data['lines'])])
    c.execute(update(h).where(h.c.tenant==tenant,h.c.id==id).values(sealed=True))
    return {'id':id,'ref':ref,**data}

def read(c,h,l,tenant,id=None,ref=None):
    q=select(h).where(h.c.tenant==tenant,h.c.sealed==True)
    if id is not None:q=q.where(h.c.id==id)
    if ref is not None:q=q.where(h.c.ref==ref)
    rows=list(c.execute(q.order_by(h.c.created,h.c.id)).mappings())
    if not rows:return []
    q=select(l).join(h,(h.c.id==l.c.journal_id)&(h.c.tenant==l.c.tenant)).where(l.c.tenant==tenant,h.c.sealed==True)
    if id is not None:q=q.where(h.c.id==id)
    if ref is not None:q=q.where(h.c.ref==ref)
    lines=defaultdict(list)
    for v in c.execute(q.order_by(l.c.journal_id,l.c.ordinal)).mappings():lines[v.journal_id].append({k:v[k] for k in ('account','debit','credit','party')})
    return [{'id':r.id,'ref':r.ref,**{k:r[k] for k in FIELDS},'lines':lines[r.id]} for r in rows]

def initialise(c,h,l,domain,chart,records,tenant,allow_migrate,install=True):
    if not c.execute(select(domain.c.sealed).where(domain.c.sealed==True)).first():
        if not install:raise RuntimeError('Missing journal seal domain; offline schema repair required.')
        c.execute(insert(domain).values(sealed=True))
    existing={r.account:(r.name,r.type,r.group_name) for r in c.execute(select(chart).where(chart.c.tenant==tenant)).mappings()}
    if set(existing)-set(CHART) or any(v!=CHART[k] for k,v in existing.items()):raise RuntimeError('Chart migration requires review.')
    for code,v in CHART.items():
        if code not in existing:
            if not install:raise RuntimeError('Missing chart account; offline schema migration required.')
            c.execute(insert(chart).values(tenant=tenant,account=code,name=v[0],type=v[1],group_name=v[2]))
    if install:
        for statement in SQLITE if c.dialect.name=='sqlite' else POSTGRES:c.exec_driver_sql(statement)
    if c.execute(select(h.c.id).where(h.c.tenant==tenant,h.c.sealed==False)).first():raise RuntimeError('Unsealed journal found; offline integrity review required.')
    legacy=list(c.execute(select(records).where(records.c.tenant==tenant,records.c.kind=='journal')).mappings())
    if not legacy:return 0
    current={r['id']:r for r in read(c,h,l,tenant)}
    n=0
    for r in legacy:
        expected={'id':r.id,'ref':r.ref,**r.data}
        if r.id in current:
            if current[r.id]!=expected:raise RuntimeError('Legacy/relational journal mismatch; migration halted.')
            continue
        if not allow_migrate:raise RuntimeError('Legacy journals require offline migration: stop all old workers, back up database, run python migrate_ledger.py --apply.')
        write(c,h,l,tenant,r.id,r.ref,r.created,r.data);n+=1
    return n
