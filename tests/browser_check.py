"""Offline browser integration: actual authenticated FastAPI responses via TestClient.
The sandbox blocks Chromium loopback navigation, so this does not test network transport.
"""
import os,tempfile,hashlib,re
from pathlib import Path
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='b'*64;os.environ['ADMIN_EMAIL']='browser@example.test';p='browser-only-test-password';salt=b'1'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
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
 browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');page.locator('.quietmetric').first.wait_for(timeout=15000);page.wait_for_timeout(4900);assert not errors,errors
 page.screenshot(path='/mnt/data/Hue_Cycle_R03_Regression_Overview.png');print('Authenticated empty-ledger overview:',page.locator('h1').inner_text())
 for width in [1440,768,390,320]:
  page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(100);assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),(width,page.evaluate('document.documentElement.scrollWidth'));page.evaluate("go('more')");page.evaluate("go('books')");page.get_by_role('button',name='Generate',exact=True).click();page.get_by_role('heading',name='Trial balance').wait_for();page.evaluate("go('cfo')");page.get_by_role('heading',name='Three financial statements').wait_for();page.evaluate("go('clients')");page.get_by_role('button',name='Onboard client').click();page.locator('#contractUpload').wait_for();page.evaluate("go('payroll')");page.evaluate("go('settings')");page.locator('[data-appearance=dark]').click();assert page.locator('body').evaluate("el=>el.classList.contains('dark')");page.locator('[data-appearance=light]').click();assert not page.locator('body').evaluate("el=>el.classList.contains('dark')");page.evaluate("go('overview')");assert not errors,errors
 page.set_viewport_size({'width':1440,'height':900});page.evaluate("go('cfo')");page.screenshot(path='/mnt/data/Hue_Cycle_R03_Regression_CFO.png');page.set_viewport_size({'width':390,'height':844});page.evaluate("setAppearance('dark');go('overview')");page.wait_for_timeout(300);page.screenshot(path='/mnt/data/Hue_Cycle_R03_Regression_Mobile.png');print('Responsive navigation and manual themes: PASS (offline API bridge)');browser.close()
