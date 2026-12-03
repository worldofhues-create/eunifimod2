"""One legal entity per process/database. Not shared-database SaaS tenancy.
Instance identity is immutable in service mode; explicit offline provisioning only.
"""
import hashlib, os, re, time, uuid
from dataclasses import dataclass
from urllib.parse import urlsplit
from sqlalchemy import Table, Column, String, Integer, BigInteger, CheckConstraint, select, insert, update, delete, inspect, text

LEGACY_ORG='hue-cycle-labs'
LEGACY_ENTITY='primary'
LEGACY_ID='legacy-r09'
SCHEMA_VERSION=10
KEYS=('HCF_ORG_ID','HCF_ENTITY_ID','HCF_INSTANCE_ID','HCF_DOCUMENT_SERIES')
ACTION='HCF_INSTANCE_OFFLINE_ACTION'

@dataclass(frozen=True)
class Binding:
    organisation_id: str
    entity_id: str
    instance_id: str
    tenant: str
    origin: str
    document_series: str
    @property
    def legacy(self):return self.instance_id==LEGACY_ID
    @property
    def host(self):return urlsplit(self.origin).netloc.lower() if self.origin else ''
    def public(self):return dict(organisation_id=self.organisation_id,entity_id=self.entity_id,instance_id=self.instance_id,document_series=self.document_series,currency='INR',isolation='dedicated_database',legacy=self.legacy,schema_version=SCHEMA_VERSION)
    def row(self):return dict(organisation_id=self.organisation_id,entity_id=self.entity_id,instance_id=self.instance_id,tenant=self.tenant,origin=self.origin,document_series=self.document_series)

LEGACY=Binding(LEGACY_ORG,LEGACY_ENTITY,LEGACY_ID,LEGACY_ORG,'','HCL')

def configured():
    env=os.getenv('APP_ENV','development')
    # The release gate is compiled into this candidate. Environment flags cannot bypass it.
    if env=='production':raise RuntimeError('R10 production is not commissioned. Use an isolated synthetic development instance; production requires a qualified release.')
    if env not in ('development','staging','test'):raise RuntimeError('Unknown APP_ENV.')
    explicit=any(os.getenv(k) for k in KEYS)
    if not explicit:
        if env!='development' and env!='test':raise RuntimeError('Staging requires an explicitly provisioned entity.')
        return LEGACY
    org,entity,ident,series=(os.getenv(k,'') for k in KEYS)
    for slug in (org,entity):
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,39}',slug):raise RuntimeError('Set valid organisation and entity IDs (lowercase slug, up to 40 characters).')
    try:
        if str(uuid.UUID(ident))!=ident or uuid.UUID(ident).version!=4:raise ValueError()
    except (ValueError,AttributeError):raise RuntimeError('HCF_INSTANCE_ID must be a stable canonical random UUIDv4.')
    if not re.fullmatch(r'[A-Z][A-Z0-9]{1,11}',series):raise RuntimeError('Set a stable uppercase document series (2–12 characters).')
    origin=os.getenv('PUBLIC_ORIGIN','');u=urlsplit(origin)
    if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or u.path or u.query or u.fragment or origin!=f'{u.scheme}://{u.netloc.lower()}':raise RuntimeError('PUBLIC_ORIGIN must be a canonical origin with no path, credentials, or trailing slash.')
    try:_=u.port
    except ValueError:raise RuntimeError('Invalid PUBLIC_ORIGIN port.')
    if not re.fullmatch(r'[a-z0-9.-]+',u.hostname) or '..' in u.hostname:raise RuntimeError('Use a DNS hostname or IPv4 address for PUBLIC_ORIGIN.')
    if env=='staging' and (u.scheme!='https' or os.getenv('COOKIE_SECURE','1')!='1'):raise RuntimeError('Staging requires HTTPS and secure cookies.')
    if env=='staging' and not re.fullmatch(r'[a-fA-F0-9]{64}',os.getenv('SESSION_KEY','')):raise RuntimeError('Staging requires a 32-byte hex SESSION_KEY.')
    primary=(org,entity)==(LEGACY_ORG,LEGACY_ENTITY)
    if primary and series!='HCL':raise RuntimeError('The legacy primary entity must retain the HCL document series.')
    tenant=LEGACY_ORG if primary else 'entity-'+hashlib.sha256((org+'\0'+entity).encode()).hexdigest()[:48]
    return Binding(org,entity,ident,tenant,origin,series)

def define(meta):
    return Table('finance_instance',meta,Column('singleton',Integer,primary_key=True),Column('organisation_id',String(40),nullable=False),Column('entity_id',String(40),nullable=False),Column('instance_id',String(36),nullable=False),Column('tenant',String(64),nullable=False),Column('origin',String(300),nullable=False),Column('document_series',String(12),nullable=False),Column('created',BigInteger,nullable=False),Column('schema_version',Integer,nullable=False),CheckConstraint('singleton = 1'))

TENANT_TABLES=('finance_records','finance_blobs','finance_journals','finance_journal_lines','finance_chart_accounts')

def verify_tenants(c,meta,binding,names):
    for name in TENANT_TABLES:
        if name in names:
            t=meta.tables[name]
            if c.execute(select(t.c.tenant).where(t.c.tenant!=binding.tenant).limit(1)).first():raise RuntimeError('Database contains records for another entity; refusing startup/provisioning.')

def drop_marker_guards(c):
    if c.dialect.name=='sqlite':
        for suffix in ('update','delete','insert'):
            c.exec_driver_sql('DROP TRIGGER IF EXISTS hcf_instance_'+suffix)
    else:c.exec_driver_sql('DROP TRIGGER IF EXISTS hcf_instance_guard ON finance_instance')

def guards(c):
    if c.dialect.name=='sqlite':
        for suffix in ('update','delete','insert'):
            c.exec_driver_sql(f"CREATE TRIGGER IF NOT EXISTS hcf_instance_{suffix} BEFORE {suffix.upper()} ON finance_instance BEGIN SELECT RAISE(ABORT,'immutable entity binding'); END")
        for name in TENANT_TABLES:
            for op in ('INSERT','UPDATE'):
                c.exec_driver_sql(f"CREATE TRIGGER IF NOT EXISTS hcf_entity_{name}_{op.lower()} BEFORE {op} ON {name} WHEN NOT EXISTS(SELECT 1 FROM finance_instance WHERE singleton=1 AND tenant=NEW.tenant) BEGIN SELECT RAISE(ABORT,'foreign entity'); END")
    else:
        c.exec_driver_sql("""CREATE OR REPLACE FUNCTION hcf_instance_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable entity binding'; END; $$""")
        c.exec_driver_sql('DROP TRIGGER IF EXISTS hcf_instance_guard ON finance_instance')
        c.exec_driver_sql('CREATE TRIGGER hcf_instance_guard BEFORE INSERT OR UPDATE OR DELETE ON finance_instance FOR EACH ROW EXECUTE FUNCTION hcf_instance_immutable()')
        c.exec_driver_sql("""CREATE OR REPLACE FUNCTION hcf_entity_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NOT EXISTS(SELECT 1 FROM finance_instance WHERE singleton=1 AND tenant=NEW.tenant) THEN RAISE EXCEPTION 'foreign entity'; END IF; RETURN NEW; END; $$""")
        for name in TENANT_TABLES:
            c.exec_driver_sql(f'DROP TRIGGER IF EXISTS hcf_entity_guard ON {name}')
            c.exec_driver_sql(f'CREATE TRIGGER hcf_entity_guard BEFORE INSERT OR UPDATE ON {name} FOR EACH ROW EXECUTE FUNCTION hcf_entity_guard()')

def bind(c,meta,table,security,binding):
    """Validate before DDL. Never silently relabel existing books or attach to another entity."""
    names=set(inspect(c).get_table_names()); action=os.getenv(ACTION,'')
    if action not in ('','provision','adopt-legacy'):raise RuntimeError('Invalid offline instance action.')
    if names-set(meta.tables):raise RuntimeError('Database has unrelated tables; use a dedicated finance database.')
    previous=c.execute(select(table)).mappings().all() if table.name in names else []
    if len(previous)>1:raise RuntimeError('Invalid entity binding.')
    prior=previous[0] if previous else None
    if table.name in names and prior is None:raise RuntimeError('Existing entity binding table is empty; restore/review offline.')
    if prior and prior['schema_version']!=SCHEMA_VERSION:raise RuntimeError('Schema revision mismatch; explicit migration required.')
    match=prior is not None and all(prior[k]==v for k,v in binding.row().items())
    old=prior is not None and all(prior[k]==v for k,v in LEGACY.row().items())
    if action=='provision':
        if binding.legacy:raise RuntimeError('Explicit entity configuration is required for provisioning.')
        if names and not match:raise RuntimeError('Provisioning requires an empty database or identical binding.')
    elif action=='adopt-legacy':
        if binding.legacy or binding.tenant!=LEGACY.tenant or not names or (prior and not old and not match):raise RuntimeError('Only the original Hue Cycle primary database can be adopted; no relabelling.')
        if not prior and 'finance_records' not in names:raise RuntimeError('No recognisable legacy database to adopt.')
    elif prior and not match:raise RuntimeError('Database entity binding mismatch; refusing startup.')
    elif not prior and not binding.legacy:raise RuntimeError('Entity not provisioned. Run provision_entity.py --apply against a dedicated empty database.')
    verify_tenants(c,meta,binding,names)
    install=bool(action or binding.legacy or os.getenv('HCF_LEDGER_OFFLINE_MIGRATION')=='1')
    if not install:
        if names!=set(meta.tables):raise RuntimeError('Incomplete entity schema; explicit migration required.')
        verify_guards(c)
        return False
    meta.create_all(c)
    if not prior:
        c.execute(insert(table).values(singleton=1,created=int(time.time()),schema_version=SCHEMA_VERSION,**binding.row()))
        if action=='adopt-legacy':c.execute(delete(security))
    elif old and action=='adopt-legacy' and not match:
        drop_marker_guards(c)
        c.execute(update(table).where(table.c.singleton==1).values(**binding.row()))
        c.execute(delete(security))
    guards(c)
    return True


def verify_guards(c):
    """Read-only runtime check: verifies required guard presence and enabled status.
    Owner-level DDL tampering is outside the threat model; runtime must not own schema.
    """
    if c.dialect.name=='sqlite':
        expected={('finance_instance','hcf_instance_'+x) for x in ('insert','update','delete')}
        expected|={(t,'hcf_entity_'+t+'_'+op) for t in TENANT_TABLES for op in ('insert','update')}
        expected|={(t,n) for t,n in [('finance_journals','hcf_journal_insert_guard'),('finance_journals','hcf_journal_seal_guard'),('finance_journals','hcf_journal_delete_guard'),('finance_journal_lines','hcf_line_insert_guard'),('finance_journal_lines','hcf_line_update_guard'),('finance_journal_lines','hcf_line_delete_guard'),('finance_records','hcf_legacy_journal_insert_guard'),('finance_records','hcf_legacy_audit_update_guard'),('finance_records','hcf_legacy_audit_delete_guard')]}
        actual={(r[0],r[1]) for r in c.exec_driver_sql("SELECT tbl_name,name FROM sqlite_master WHERE type='trigger'")}
    else:
        expected={('finance_instance','hcf_instance_guard'),('finance_journals','hcf_header_guard'),('finance_journal_lines','hcf_line_guard'),('finance_records','hcf_archive_guard')}
        expected|={(t,'hcf_entity_guard') for t in TENANT_TABLES}
        actual={(r[0],r[1]) for r in c.exec_driver_sql("SELECT c.relname,t.tgname FROM pg_catalog.pg_trigger t JOIN pg_catalog.pg_class c ON c.oid=t.tgrelid JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema() AND NOT t.tgisinternal AND t.tgenabled IN ('O','A')")}
    if expected-actual:raise RuntimeError('Required database guards missing or disabled; stop service and repair schema offline.')
