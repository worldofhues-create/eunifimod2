"""Actual authenticated API browser bridge, no network or real financial data."""
import os,tempfile,hashlib,re
from datetime import date
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='d'*64,ADMIN_EMAIL='batch-browser@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0')
os.environ.pop('DATABASE_URL',None)
p='batch-browser-password';salt=b'7'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
a.today=lambda:date(2026,12,6);out=[];a.mail.configured=lambda:True;a.mail.send=lambda *args:out.append(args)
c=TestClient(a.app);assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':p}).status_code==200;assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',out[-1][2]).group(1)}).status_code==200
h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
def post(path,data):
    r=c.post('/api/'+path,headers=h,json={**data,'confirm':True});assert r.status_code==200,r.text;return r.json()
post('books/journal',dict(date='2026-11-01',reference='SYNTHETIC-CAP',memo='Illustrative fixture capital',flow='financing',lines=[dict(account='1100',debit='10000'),dict(account='3100',credit='10000')]))
html=c.get('/').text;bridge="""<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>""";html=html.replace('<head>','<head>'+bridge,1)
def call(path,method,headers,body):
    r=c.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce');page.set_default_timeout(8000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');page.locator('.quietmetric').first.wait_for(timeout=15000);page.evaluate("finishOrigin();go('integratedPlan')")
    page.get_by_role('heading',name='See the consequences.').wait_for();page.evaluate('budgetModal()');page.locator('#liveform [name=revenue]').fill('2000');page.locator('#liveform [name=expense]').fill('1500');page.locator('#liveform [name=reason]').fill('Synthetic budget');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("!document.querySelector('#liveform') || !document.querySelector('#liveform').offsetParent",timeout=10000)
    page.evaluate('integratedForecastModal()');page.locator('#liveform [name=reason]').fill('Synthetic management scenario');page.locator('#liveform [name=months]').fill('[{"revenue":"2000","payroll":"1000","operating_cost":"500","collection_rate":"70","supplier_payment_rate":"50"}]');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("financePlan && financePlan.forecast && financePlan.forecast.scenarios.base.length===1")
    page.evaluate("go('huesCases');huesPolicyModal()");page.locator('#liveform [name=enabled]').select_option('yes');page.locator('#liveform [name=r_task_overdue]').check();page.locator('#liveform [name=reason]').fill('Synthetic policy');page.locator('#liveform input[type=checkbox][required]').check();page.locator('#liveform button[type=submit]').click();page.wait_for_function("huesState.policy && huesState.policy.enabled")
    outdir=Path(os.getenv('CAPTURE_DIR','./test-captures'));outdir.mkdir(exist_ok=True,parents=True)
    # R19 actual board workflow, including saved PDF link and immutable snapshot history.
    page.evaluate("go('cfo')");page.locator('#reportMonth').fill('2026-11');page.evaluate('generateCFO()');page.get_by_role('heading',name='Three financial statements',exact=True).wait_for();page.get_by_role('button',name='Generate board pack').click();page.wait_for_function('savedBoardPacks.length===1',timeout=15000)
    pack=c.get('/api/cfo/board-packs').json()[0];assert c.get('/api/cfo/board-packs/'+pack['id']+'.pdf').status_code==200
    views={'cfo':'Board report archive','projects':'Tasks & subtasks','advancedPayroll':'Independent review queue','integratedPlan':'Actual versus budget','huesCases':'Action register','exchange':'Signed exchange','commissioning':'Remaining release gates'}
    for width in (1440,768,390,320):
        page.set_viewport_size({'width':width,'height':900})
        for v,heading in views.items():
            page.evaluate('go('+repr(v)+')');page.get_by_role('heading',name=heading,exact=True).wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(v,width);assert not errors,errors
            if width==1440:page.screenshot(path=str(outdir/('R19_'+v+'.png')),full_page=True)
        print('Commissioning surfaces width',width,'PASS',flush=True)
    page.set_viewport_size({'width':390,'height':844});page.evaluate("setAppearance('dark');go('integratedPlan')");page.screenshot(path=str(outdir/'R18_FPNA_Mobile.png'),full_page=True)
    assert not errors,errors;browser.close();print('Budget, forecast, Hues policy and all commissioning and R19 views: PASS',flush=True)
