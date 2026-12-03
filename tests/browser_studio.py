"""Bounded browser integration against authenticated FastAPI responses.
Transport is an offline bridge (the sandbox may restrict direct HTTP navigation).
No external network or genuine business records.
"""
import os,tempfile,hashlib,re
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='b'*64,ADMIN_EMAIL='studio-browser@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0')
os.environ.pop('DATABASE_URL',None)
p='studio-browser-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
out=[];a.mail.configured=lambda:True;a.mail.send=lambda *args:out.append(args)
client=TestClient(a.app);assert client.post('/api/auth/start',json={'email':a.ADMIN,'password':p}).status_code==200;code=re.search(r'\b(\d{6})\b',out[-1][2]).group(1);assert client.post('/api/auth/verify',json={'code':code}).status_code==200
html=client.get('/').text
bridge="""<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>"""
html=html.replace('<head>','<head>'+bridge,1)
def call(path,method,headers,body):
    r=client.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');page.locator('.quietmetric').first.wait_for(timeout=12000);page.evaluate("finishOrigin();go('automations')");page.get_by_role('heading',name='Automation rules',exact=True).wait_for()
 for width in [1440,768,390,320]:
  page.set_viewport_size({'width':width,'height':900});page.evaluate("go('automations')");page.wait_for_timeout(100);assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),(width,page.evaluate('document.documentElement.scrollWidth'));assert page.get_by_role('heading',name='Execution history',exact=True).count()==1;assert not errors,errors
  print('Studio width',width,'PASS',flush=True)
 page.set_viewport_size({'width':1440,'height':900});page.evaluate("go('automations');studioEdit('task_due')");page.locator('#liveform [name=enabled]').select_option('yes');page.locator('#liveform [name=run_minute]').fill('0');page.locator('#liveform [name=reason]').fill('Synthetic browser review');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("studioState.rules.some(x=>x.key==='task_due'&&x.enabled)");page.evaluate("studioEditFields('project')");page.locator('#liveform [name=req_description]').select_option('yes');page.locator('#liveform [name=reason]').fill('Synthetic required field');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("studioState.field_policies.some(x=>x.key==='project')");page.evaluate("studioPreview('task_due')");page.get_by_text('Read-only simulation',exact=False).wait_for();page.evaluate("closeModal();setAppearance('dark')");assert page.locator('body').evaluate("e=>e.classList.contains('dark')");page.evaluate("setAppearance('light')");assert not page.locator('body').evaluate("e=>e.classList.contains('dark')");assert not errors,errors
 outdir=Path(os.getenv('CAPTURE_DIR','./test-captures'));outdir.mkdir(exist_ok=True,parents=True)
 page.screenshot(path=str(outdir/'R08_Studio_Desktop.png'));page.set_viewport_size({'width':390,'height':844});page.evaluate("setAppearance('dark');go('automations')");page.screenshot(path=str(outdir/'R08_Studio_Mobile.png'));print('Config, field policy, preview, themes: PASS',flush=True)
 for width in (1440,768,390,320):
  page.set_viewport_size({'width':width,'height':900});page.evaluate("setAppearance('light');go('settings')");page.get_by_role('heading',name='Legal entity',exact=True).wait_for();assert page.get_by_text('hue-cycle-labs',exact=True).count()>=1;assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),width;assert not errors,errors
  print('Entity settings width',width,'PASS',flush=True)
 page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(outdir/'R10_Entity_Settings.png'))
 for width in (1440,768,390,320):
  page.set_viewport_size({'width':width,'height':900});page.evaluate("go('statutory')");page.get_by_role('heading',name='Effective-dated rules',exact=True).wait_for();assert page.get_by_role('heading',name='Input credit evidence',exact=True).count()==1;assert page.get_by_role('heading',name='TDS deposits',exact=True).count()==1;assert page.get_by_role('heading',name='Book input credit reversals',exact=True).count()==1;assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),width;assert not errors,errors
  print('Statutory workspace width',width,'PASS',flush=True)
 page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(outdir/'R12_Statutory_Desktop.png'));page.evaluate('statutoryUpload()');page.locator('#liveform [name=kind]').select_option('tds_challan');assert page.locator('#liveform [name=file]').count()==1;page.evaluate('closeModal()');browser.close()
