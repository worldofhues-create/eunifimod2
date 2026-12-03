"""Authenticated Control Centre against actual local API via an offline browser bridge."""
import os,tempfile,hashlib,re
from pathlib import Path
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='c'*64,ADMIN_EMAIL='owner-ui@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0')
os.environ.pop('DATABASE_URL',None)
p='synthetic-browser-owner';salt=b'x'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(p.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
sent=[];a.mail.configured=lambda:True;a.mail.send=lambda *args:sent.append(args)
owner=TestClient(a.app)
def signin(c,email,pw):
    assert c.post('/api/auth/start',json={'email':email,'password':pw}).status_code==200
    assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)}).status_code==200
    return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
h=signin(owner,a.ADMIN,p)
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage']);page=browser.new_page(viewport={'width':1440,'height':900},color_scheme='light');page.set_default_timeout(6000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def render_for(page,client):
        import base64
        html=client.get('/control').text
        js=client.get('/static/control.js');assert js.status_code==200
        logo=base64.b64encode(client.get('/brand-logo').content).decode()
        html=html.replace('src="/brand-logo"','src="data:image/png;base64,'+logo+'"').replace('<script src="/static/control.js" defer></script>','<script>'+js.text+'</script>')
        html=html.replace('<head>','<head><script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||"GET",opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>',1)
        def call(path,method,headers,body):
            r=client.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
        page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded')
    render_for(page,owner);page.wait_for_function("!document.getElementById('workspace').hidden && document.querySelectorAll('#lines .entry').length===2")
    page.locator('#invite [name=name]').fill('Synthetic reviewer');page.locator('#invite [name=email]').fill('reviewer-ui@example.test');page.locator('#invite [name=role]').select_option('finance_reviewer');page.locator('#invite button').click();page.locator('#credential').wait_for();secret=page.locator('#temporary').input_value();assert secret;page.locator('#clearcredential').click();page.get_by_text('reviewer-ui@example.test',exact=False).wait_for()
    reviewer=TestClient(a.app);rh=signin(reviewer,'reviewer-ui@example.test',secret);new='personal-synthetic-reviewer';assert reviewer.post('/api/identity/password',headers=rh,json={'current_password':secret,'password':new}).status_code==200;rh=signin(reviewer,'reviewer-ui@example.test',new)
    page.on('dialog',lambda d:d.accept());page.locator('#enable').click();page.wait_for_function("document.getElementById('policy').textContent.startsWith('Independent approval')")
    page.locator('#proposal [name=reference]').fill('UI-TEST-1');page.locator('#proposal [name=memo]').fill('Synthetic capital contribution');page.locator('#proposal [name=flow]').select_option('financing');page.locator('.entry').nth(0).locator('.account').select_option('1100');page.locator('.entry').nth(0).locator('.debit').fill('1000');page.locator('.entry').nth(1).locator('.account').select_option('3100');page.locator('.entry').nth(1).locator('.credit').fill('1000');page.locator('#proposal button.primary').click();page.get_by_text('UI-TEST-1 / pending',exact=True).wait_for()
    for width in (1440,768,390,320):
        page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width;print('Control owner width',width,'PASS',flush=True)
    out=Path(os.getenv('CAPTURE_DIR','./test-captures'));out.mkdir(parents=True,exist_ok=True);page.set_viewport_size({'width':1440,'height':900});page.screenshot(path=str(out/'R09_Control_Desktop.png'),full_page=True)
    page2=browser.new_page(viewport={'width':390,'height':844},color_scheme='dark');page2.set_default_timeout(6000);page2.on('pageerror',lambda e:errors.append(str(e)));render_for(page2,reviewer);page2.get_by_text('UI-TEST-1 / pending',exact=True).wait_for();assert page2.locator('#staffpanel').is_hidden() and page2.locator('#propose').is_hidden();page2.locator('#queue input').fill('Reviewed synthetic evidence');page2.get_by_role('button',name='approve',exact=True).click();page2.get_by_text('UI-TEST-1 / approved',exact=True).wait_for();page2.locator('#bookrange button').click();page2.get_by_text('Period debit',exact=False).wait_for();assert '1,000.00' in page2.locator('#books').inner_text();page2.screenshot(path=str(out/'R09_Control_Reviewer_Mobile.png'),full_page=True);assert not errors,errors;browser.close();print('Invite, governance, proposal, reviewer posting: PASS',flush=True)
