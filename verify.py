#!/usr/bin/env python3
"""Fail-safe isolated synthetic test runner. Never inherits production credentials.
Each legacy test module configures its own SQLite database at import time, so collecting
all files in a single Python interpreter is deliberately unsupported.
"""
import os,sys,subprocess,pathlib,json,time,concurrent.futures
ROOT=pathlib.Path(__file__).resolve().parent
MODULES=['test_finance','test_operations','test_controls','test_adjustments','test_migration','test_workforce','test_studio','test_foundation','test_instances','test_statutory','test_tax_settlement','test_treasury','test_commissioning_batch','test_r19','test_r20','test_r21']
# Only pass OS/runtime settings, not DATABASE_URL, provider keys, issuer data or app flags.
ALLOW={'PATH','HOME','LANG','LC_ALL','LC_CTYPE','SYSTEMROOT','WINDIR','TMP','TEMP','TMPDIR','LD_LIBRARY_PATH','DYLD_LIBRARY_PATH','SSL_CERT_FILE','SSL_CERT_DIR','VIRTUAL_ENV'}
env={k:v for k,v in os.environ.items() if k in ALLOW};env.update(PYTHONPATH=str(ROOT),APP_ENV='development',COOKIE_SECURE='0',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',AUTO_ISSUE_ENABLED='0',WORKFORCE_AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0',HUES_AUTOMATION_ENABLED='0',WORKFLOW_AUTOMATION_ENABLED='0',ALLOW_AI_CONTRACTS='0',RAZORPAY_TEST_ENABLED='0',TZ_NAME='Asia/Kolkata',PYTHONUNBUFFERED='1')
checks=[(name,[sys.executable,'-m','pytest','-q','tests/'+name+'.py']) for name in MODULES]
checks += [(name,['node','--check',name]) for name in ('live.js','static/workforce.js','static/control.js','static/hrms.js','integrations/eunifi/statement.mjs','integrations/eunifi/signed-statement.mjs','integrations/work-companion/worker.js','integrations/work-companion/popup.js')]
if '--browser' in sys.argv:
    checks.append(('browser_r21',[sys.executable,'-m','pytest','-q','tests/test_r21.py']))
    checks.append(('browser_studio',[sys.executable,'tests/browser_studio.py']))
    checks.append(('browser_control',[sys.executable,'tests/browser_control.py']))
    checks.append(('browser_treasury',[sys.executable,'tests/browser_treasury.py']))
    checks.append(('browser_commissioning',[sys.executable,'tests/browser_commissioning.py']))
    checks.append(('browser_r20',[sys.executable,'tests/browser_r20.py']))
    if 'CHROMIUM_PATH' in os.environ:env['CHROMIUM_PATH']=os.environ['CHROMIUM_PATH']
    if 'CAPTURE_DIR' in os.environ:env['CAPTURE_DIR']=os.environ['CAPTURE_DIR']
def run(check):
    label,cmd=check;start=time.monotonic()
    try:
        p=subprocess.run(cmd,cwd=ROOT,env={**env,**({'CAPTURE_R21':'1'} if label=='browser_r21' else {})},timeout=120 if label=='test_instances' else 60,check=False,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True);code=p.returncode;log=p.stdout
    except subprocess.TimeoutExpired as e:code=124;log=(e.stdout or b'');log=log.decode(errors='replace') if isinstance(log,bytes) else log
    except OSError as e:code=127;log=type(e).__name__
    return {'check':label,'exit_code':code,'seconds':round(time.monotonic()-start,2)},log
results=[]
def report(result):
    row,log=result;results.append(row);print('\n=== '+row['check']+' ===',flush=True);print(log, end='' if log.endswith('\n') else '\n',flush=True);print('PASS' if row['exit_code']==0 else f"FAIL ({row['exit_code']})",flush=True)
# Each API fixture uses a separate interpreter/database. Bound independent work; run browser checks separately.
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    for result in pool.map(run,[x for x in checks if not x[0].startswith('browser_')]):report(result)
for check in checks:
    if check[0].startswith('browser_'):report(run(check))
print('\n'+json.dumps(results,indent=2),flush=True)
sys.exit(int(any(x['exit_code'] for x in results)))
