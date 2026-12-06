"""Exercise the R20 screens using real authenticated local API responses."""
import os,tempfile,hashlib,re
from datetime import date
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='b'*64,ADMIN_EMAIL='r20-browser@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0')
os.environ.pop('DATABASE_URL',None)
p='r20-browser-password';salt=b'8'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a,books
from store import tx
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
a.today=lambda:date(2026,12,6);out=[];a.mail.configured=lambda:True;a.mail.send=lambda *args:out.append(args)
c=TestClient(a.app);assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':p}).status_code==200;assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',out[-1][2]).group(1)}).status_code==200
with tx() as db:
    books.post(db,'synthetic_source','FIXTURE-REV','2026-11-15',[books.line('1100',100000),books.line('4200',credit=100000)],a.ADMIN,'Synthetic revenue')
    books.post(db,'synthetic_source','FIXTURE-COST','2026-11-16',[books.line('5200',60000),books.line('1100',credit=60000)],a.ADMIN,'Synthetic cost')
html=c.get('/').text;bridge="""<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>""";html=html.replace('<head>','<head>'+bridge,1)
def call(path,method,headers,body):
    r=c.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');page.locator('.quietmetric').first.wait_for(timeout=15000)
    page.evaluate("finishOrigin();go('profitability')");page.locator('#profitMonth').fill('2026-11');page.get_by_role('button',name='Load ledger').click();page.wait_for_function('profitState && profitState.basis.lines.length===2')
    for i in range(2):
        page.evaluate(f'profitLineModal(profitState.basis.lines[{i}].key)');page.locator('#liveform [name=client_0]').select_option('corporate');page.locator('#liveform [name=amount_0]').fill(str(page.evaluate(f'Math.abs(profitState.basis.lines[{i}].amount)/100')));page.locator('#liveform button[type=submit]').click();page.wait_for_function(f'Object.keys(allocationDraft).length==={i+1}')
    page.evaluate('prepareProfitAllocation()');page.locator('#liveform [name=reason]').fill('Synthetic exact allocation');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function('profitState.versions.length===1');assert c.get('/api/profitability?month=2026-11').json()['versions'][0]['status']=='pending'
    page.evaluate("go('workflowBuilder');workflowModal()");page.locator('#liveform [name=key]').fill('synthetic-deadline');page.locator('#liveform [name=template]').select_option('task_overdue');page.locator('#liveform [name=owner]').select_option(a.ADMIN);page.locator('#liveform [name=reason]').fill('Synthetic deadline review');page.locator('#liveform [name=field_0]').select_option('priority');page.locator('#liveform [name=value_0]').fill('urgent');page.locator('#liveform [name=submit_mode]').select_option('prepare');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function('workflowState.rules.length===1');assert c.get('/api/workflows').json()['rules'][0]['status']=='pending'
    outdir=Path(os.getenv('CAPTURE_DIR','./test-captures'));outdir.mkdir(exist_ok=True,parents=True)
    for width in (1440,768,390,320):
        page.set_viewport_size({'width':width,'height':900})
        for view,heading in [('profitability','Source coverage'),('workflowBuilder','Workflow versions')]:
            page.evaluate('go('+repr(view)+')');page.get_by_role('heading',name=heading,exact=True).wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(view,width);assert not errors,errors
            if width in (1440,390):page.screenshot(path=str(outdir/('R20_'+view+'_'+str(width)+'.png')),full_page=True)
        print('R20 views width',width,'PASS',flush=True)
    browser.close();print('R20 allocation and workflow real form submissions: PASS',flush=True)
