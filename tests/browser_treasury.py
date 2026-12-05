"""R13 browser integration against authenticated FastAPI responses.
Transport is an offline bridge (the sandbox may restrict direct HTTP navigation).
No external network or genuine business records.
"""
import os,tempfile,hashlib,re
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='b'*64,ADMIN_EMAIL='studio-browser@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0')
os.environ.pop('DATABASE_URL',None)
p='studio-browser-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a
from datetime import date
a.today=lambda:date(2026,12,5)
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
out=[];a.mail.configured=lambda:True;a.mail.send=lambda *args:out.append(args)
client=TestClient(a.app);assert client.post('/api/auth/start',json={'email':a.ADMIN,'password':p}).status_code==200;code=re.search(r'\b(\d{6})\b',out[-1][2]).group(1);assert client.post('/api/auth/verify',json={'code':code}).status_code==200
h={'X-CSRF-Token':client.get('/api/session').json()['csrf']}
def post(path,data):
    r=client.post('/api/'+path,headers=h,json={**data,'confirm':True});assert r.status_code==200,r.text;return r.json()
post('banking/import',dict(source='Synthetic primary',csv='date,reference,credit,debit,description\n2026-12-03,DEMO-TRANSFER,0,500,Synthetic debit\n'))
html=client.get('/').text
bridge="""<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>"""
html=html.replace('<head>','<head>'+bridge,1)
def call(path,method,headers,body):
    r=client.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(7000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');page.locator('.quietmetric').first.wait_for(timeout=12000);page.evaluate("finishOrigin();go('treasury')")
    page.get_by_role('heading',name='Asset register',exact=True).wait_for()
    page.evaluate('treasuryMap()');page.locator('#liveform [name=account]').select_option('1141');page.locator('#liveform [name=label]').fill('Synthetic reserve bank 1234');page.locator('#liveform [name=alias]').fill('reserve-1234');page.locator('#liveform [name=evidence]').fill('Reviewed synthetic account');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("treasuryState.accounts.some(x=>x.account==='1141')")
    page.evaluate('treasuryImport()');page.locator('#liveform [name=source]').fill('Synthetic reserve statement');page.locator('#liveform [name=csv]').fill('date,reference,credit,debit,description\n2026-12-03,DEMO-TRANSFER,500,0,Synthetic credit\n');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("treasuryState.lines.length===2")
    page.evaluate('treasuryTransfer()');page.locator('#liveform [name=reason]').fill('Synthetic transfer evidence');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("treasuryState.reviews.length===1")
    page.evaluate("treasuryInspect(treasuryState.reviews[0].id)");page.get_by_text('Independent review required.',exact=False).wait_for();assert page.locator('#liveform [name=decision]').count()==1;page.evaluate('closeModal()')
    page.evaluate("assetUpload('asset_purchase')");assert page.locator('#liveform [name=kind]').input_value()=='asset_purchase';assert page.locator('#liveform [name=file]').count()==1;page.evaluate('closeModal()')
    for width in (1440,768,390,320):
        page.set_viewport_size({'width':width,'height':900});page.evaluate("go('treasury')");page.get_by_role('heading',name='Independent review queue',exact=True).wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width;assert not errors,errors;print('Assets & treasury width',width,'PASS',flush=True)
    outdir=Path(os.getenv('CAPTURE_DIR','./test-captures'));outdir.mkdir(exist_ok=True,parents=True);page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(outdir/'R13_Treasury_Desktop.png'),full_page=True);page.set_viewport_size({'width':390,'height':844});page.evaluate("setAppearance('dark');go('treasury')");page.screenshot(path=str(outdir/'R13_Treasury_Mobile.png'),full_page=True)
    assert not errors,errors;browser.close();print('Mapped account, CSV import, transfer proposal, review and evidence form: PASS',flush=True)
