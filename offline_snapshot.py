"""Offline SQLite development snapshot and restore rehearsal, never a production backup service.
Stop workers first. Backups contain private financial data: keep encrypted at rest and restrict access.
Creates new directories only; restores never overwrite any database. Auth sessions are excluded.
"""
import argparse, hashlib, json, os, shutil, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing
from instance import configured, SCHEMA_VERSION, TENANT_TABLES

SNAP='snapshot.sqlite3'; MANIFEST='manifest.json'
TABLES=(*TENANT_TABLES,'finance_journal_seal_domain','finance_instance','finance_security')

def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def ro(path):
    if not path.is_file():raise RuntimeError('Database file not found.')
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)

def inspect_db(c,binding):
    c.row_factory=sqlite3.Row
    if [r[0] for r in c.execute('PRAGMA integrity_check')]!=['ok']:raise RuntimeError('SQLite integrity check failed.')
    if c.execute('PRAGMA foreign_key_check').fetchone():raise RuntimeError('Foreign-key check failed.')
    if {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}!=set(TABLES):raise RuntimeError('Unexpected database schema.')
    row=c.execute('SELECT * FROM finance_instance WHERE singleton=1').fetchone()
    if not row or row['schema_version']!=SCHEMA_VERSION or any(row[k]!=v for k,v in binding.row().items()):raise RuntimeError('Snapshot entity binding mismatch.')
    for t in TENANT_TABLES:
        if c.execute(f'SELECT 1 FROM {t} WHERE tenant<>? LIMIT 1',(binding.tenant,)).fetchone():raise RuntimeError('Foreign entity data in snapshot.')
    if c.execute('SELECT 1 FROM finance_journals WHERE sealed<>1 LIMIT 1').fetchone():raise RuntimeError('Unsealed journal in snapshot.')
    if c.execute('''SELECT 1 FROM finance_journals j WHERE (SELECT count(*) FROM finance_journal_lines l WHERE l.journal_id=j.id AND l.tenant=j.tenant) NOT BETWEEN 2 AND 100 OR j.total<>(SELECT COALESCE(sum(l.debit),0) FROM finance_journal_lines l WHERE l.journal_id=j.id AND l.tenant=j.tenant) OR j.total<>(SELECT COALESCE(sum(l.credit),0) FROM finance_journal_lines l WHERE l.journal_id=j.id AND l.tenant=j.tenant) LIMIT 1''').fetchone():raise RuntimeError('Unbalanced journal in snapshot.')
    return {t:c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in TABLES}

def make_snapshot(source,out,binding):
    # Only ever delete a directory this invocation successfully created.
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    try:
        target=out/SNAP
        with closing(ro(source)) as src,closing(sqlite3.connect(target)) as dest:
            deadline=time.monotonic()+60
            def progress(status,remaining,total):
                if time.monotonic()>deadline:raise RuntimeError('Snapshot exceeded bounded read time; stop all database writers and retry.')
            src.backup(dest,pages=128,progress=progress,sleep=.05);os.chmod(target,0o600)
            dest.execute('PRAGMA foreign_keys=ON')
            inspect_db(dest,binding)
            dest.execute('DELETE FROM finance_security');dest.commit()
            # Keep the snapshot standalone (no WAL dependency).
            dest.execute('PRAGMA journal_mode=DELETE')
            counts=inspect_db(dest,binding)
        manifest=dict(format='hcf-sqlite-r10',created_utc=datetime.now(timezone.utc).isoformat(),binding=binding.row(),schema_version=SCHEMA_VERSION,sha256=file_hash(target),rows=counts,auth_sessions_excluded=True)
        with os.fdopen(os.open(out/MANIFEST,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:json.dump(manifest,f,indent=2,sort_keys=True)
        return manifest
    except BaseException:shutil.rmtree(out);raise

def verify_snapshot(bundle,binding):
    path=bundle/SNAP;manifest=json.loads((bundle/MANIFEST).read_text())
    if manifest.get('format')!='hcf-sqlite-r10' or manifest.get('schema_version')!=SCHEMA_VERSION or manifest.get('binding')!=binding.row() or manifest.get('auth_sessions_excluded') is not True:raise RuntimeError('Snapshot manifest does not match the configured entity.')
    if file_hash(path)!=manifest.get('sha256'):raise RuntimeError('Snapshot checksum mismatch.')
    with closing(ro(path)) as c:
        counts=inspect_db(c,binding)
        if counts!=manifest.get('rows') or counts['finance_security']!=0:raise RuntimeError('Snapshot counts or session exclusion mismatch.')
    return manifest

def restore_snapshot(bundle,out,binding):
    verify_snapshot(bundle,binding)
    out.mkdir(mode=0o700,parents=False,exist_ok=False)
    try:
        target=out/'finance.db'
        with (bundle/SNAP).open('rb') as f,os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as dest:shutil.copyfileobj(f,dest)
        manifest=verify_snapshot(bundle,binding)
        if file_hash(target)!=manifest['sha256']:raise RuntimeError('Restored file checksum mismatch.')
        with closing(ro(target)) as c:inspect_db(c,binding)
        return manifest
    except BaseException:shutil.rmtree(out);raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['backup','verify','restore']);p.add_argument('--bundle',type=Path,required=True);p.add_argument('--source',type=Path);p.add_argument('--restore-dir',type=Path);a=p.parse_args()
    if os.getenv('DATABASE_URL'):raise RuntimeError('This tool is SQLite-only. Use PostgreSQL backup tooling for PostgreSQL.')
    binding=configured()
    if a.action=='backup':
        if not a.source: p.error('--source required')
        result=make_snapshot(a.source,a.bundle,binding)
    elif a.action=='verify':result=verify_snapshot(a.bundle,binding)
    else:
        if not a.restore_dir:p.error('--restore-dir required')
        result=restore_snapshot(a.bundle,a.restore_dir,binding)
    print(json.dumps(dict(status='verified',action=a.action,instance_id=binding.instance_id,sha256=result['sha256'],rows=result['rows']),indent=2))
if __name__=='__main__':main()
