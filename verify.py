#!/usr/bin/env python3
"""Fail-safe isolated synthetic test runner. Never inherits production credentials.
Each legacy test module configures its own SQLite database at import time, so collecting
all files in a single Python interpreter is deliberately unsupported.
"""
import os,sys,subprocess,pathlib,json,time
ROOT=pathlib.Path(__file__).resolve().parent
MODULES=['test_finance','test_operations','test_controls','test_adjustments','test_migration','test_workforce','test_studio']
# Only pass OS/runtime settings, not DATABASE_URL, provider keys, issuer data or app flags.
ALLOW={'PATH','HOME','LANG','LC_ALL','LC_CTYPE','SYSTEMROOT','WINDIR','TMP','TEMP','TMPDIR','LD_LIBRARY_PATH','DYLD_LIBRARY_PATH','SSL_CERT_FILE','SSL_CERT_DIR','VIRTUAL_ENV'}
env={k:v for k,v in os.environ.items() if k in ALLOW};env.update(PYTHONPATH=str(ROOT),APP_ENV='development',COOKIE_SECURE='0',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',AUTO_ISSUE_ENABLED='0',WORKFORCE_AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0',ALLOW_AI_CONTRACTS='0',RAZORPAY_TEST_ENABLED='0',TZ_NAME='Asia/Kolkata',PYTHONUNBUFFERED='1')
checks=[(name,[sys.executable,'-m','pytest','-q','tests/'+name+'.py']) for name in MODULES]
checks += [(name,['node','--check',name]) for name in ('live.js','static/workforce.js')]
if '--browser' in sys.argv:
    checks.append(('browser_studio',[sys.executable,'tests/browser_studio.py']))
    if 'CHROMIUM_PATH' in os.environ:env['CHROMIUM_PATH']=os.environ['CHROMIUM_PATH']
    if 'CAPTURE_DIR' in os.environ:env['CAPTURE_DIR']=os.environ['CAPTURE_DIR']
results=[]
for label,cmd in checks:
    print('\n=== '+label+' ===',flush=True);start=time.monotonic()
    try:
        p=subprocess.run(cmd,cwd=ROOT,env=env,timeout=60,check=False);code=p.returncode
    except subprocess.TimeoutExpired:code=124
    except OSError as e:print(type(e).__name__,flush=True);code=127
    results.append({'check':label,'exit_code':code,'seconds':round(time.monotonic()-start,2)})
    print('PASS' if code==0 else f'FAIL ({code})',flush=True)
print('\n'+json.dumps(results,indent=2),flush=True)
sys.exit(int(any(x['exit_code'] for x in results)))
