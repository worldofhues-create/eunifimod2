"""R04 synthetic evidence only. No external financial actions."""
import os,tempfile,hashlib,re,io
from datetime import date
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='d'*64;os.environ['ADMIN_EMAIL']='controls@example.test';pw='controls-fixture-password';salt=b'3'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ.update(ISSUER_NAME='Hue Cycle / TEST',ISSUER_ADDRESS='Synthetic',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='TEST')
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from docx import Document
from store import tx,all_of
import app as a

def test_controls(monkeypatch):
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args));monkeypatch.setattr(a,'today',lambda:date(2026,10,31));c=TestClient(a.app)
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    assert c.get('/api/controls').status_code==401;assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200;h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,json=d,headers=headers);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,r.text;return r.json()
    def upload(label,fee):
        quotes={'party':'Signed synthetic customer agreement '+label,'fee':'Fixed service fee INR '+fee,'duration':'Approved contractual dates '+label,'billing':'One time professional services charge'};doc=Document()
        for v in quotes.values():doc.add_paragraph(v)
        b=io.BytesIO();doc.save(b);r=c.post('/api/contracts',headers=h,files={'file':(label+'.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert r.status_code==200,r.text;return r.json(),{k:{'page':1,'quote':v} for k,v in quotes.items()}
    old,ev=upload('old','1000');new,nev=upload('new','1500');terms={'contract_id':old['id'],'name':'Synthetic renewal client','email':'client@example.test','base':'1000','gst_rate':'0','tds_rate':'0','tax_basis':'Test only','start':'2026-10-01','end':'2026-10-31','frequency':'once','months':[],'billing_day':31,'due_days':15,'description':'Original services','approved':True,'evidence':ev};cl=post('clients',terms)
    other=post('clients',{**terms,'name':'Unresolved client','email':'other@example.test'});inv=post('invoices',{'client_id':cl['id'],'issue_date':'2026-10-31','due_date':'2026-11-15','period':'2026-10'});other_inv=post('invoices',{'client_id':other['id'],'issue_date':'2026-10-31','due_date':'2026-11-15','period':'2026-10'});
    proposal={**terms,'contract_id':new['id'],'client_id':cl['id'],'kind':'renewal','start':'2026-11-30','end':'2026-12-31','base':'1500','evidence':nev,'reason':'Signed renewal test','confirm':True};post('legal/transitions',{**proposal,'evidence':{**nev,'fee':{'page':1,'quote':'Unsupported fee statement'}}},422);t=post('legal/transitions',proposal);post('legal/transitions',proposal,422);post('legal/transitions/'+t['id']+'/activate',{'confirm':True},422);assert get('state')['client'][0]['contract_id']==old['id'];post('invoices/'+inv['id']+'/issue',{'confirm':True});t2=post('legal/transitions',{**proposal,'client_id':other['id']});
    monkeypatch.setattr(a,'today',lambda:date(2026,11,30));assert a.run_schedule()==0;assert any('renewal:' in x['ref'] for x in get('state')['outbox']);post('invoices',{'client_id':cl['id'],'issue_date':'2026-11-30','due_date':'2026-12-15','period':'2026-11'},422);post('legal/transitions/'+t2['id']+'/activate',{'confirm':True},422);post('legal/transitions/'+t2['id']+'/cancel',{'confirm':True,'reason':'Unresolved original invoice'});post('legal/transitions/'+t['id']+'/activate',{'confirm':True});post('legal/transitions/'+t['id']+'/activate',{'confirm':True},422);active=next(x for x in get('state')['client'] if x['id']==cl['id']);assert active['contract_id']==new['id'] and not active['auto_issue'] and not active['portal_share_contract'];new_inv=post('invoices',{'client_id':cl['id'],'issue_date':'2026-11-30','due_date':'2026-12-15','period':'2026-11'});assert new_inv['id']!=inv['id'] and new_inv['base']==150000;assert post('invoices',{'client_id':cl['id'],'issue_date':'2026-11-30','due_date':'2026-12-15','period':'2026-11'})['id']==new_inv['id'];post('invoices/'+new_inv['id']+'/issue',{'confirm':True})
    # Prospective same-model advanced amendment; no mixing of fixed-fee re-pricing.
    adv=post('clients',{**terms,'name':'Advanced client','email':'advanced@example.test','base':'0','frequency':'advanced','start':'2026-11-01','end':'2026-12-31'});amend={**proposal,'client_id':adv['id'],'kind':'amendment','base':'0','frequency':'advanced','start':'2026-11-30'};am=post('legal/transitions',amend);post('legal/transitions/'+am['id']+'/activate',{'confirm':True});assert next(x for x in get('state')['client'] if x['id']==adv['id'])['contract_id']==new['id'];post('legal/transitions',{**proposal,'client_id':cl['id'],'contract_id':old['id'],'kind':'amendment','start':'2026-12-01'},422)
    with tx() as db:assert all_of(db,'contract_history')[0]['terms']['contract_id']==old['id']
    # Freeze blocked by unresolved draft in Oct, but September can be frozen.
    assert get('controls/close?month=2026-10')['blockers'];post('controls/close',{'month':'2026-10','note':'Test','confirm':True},422);post('controls/close',{'month':'2026-11','note':'Test','confirm':True},422)
    # Offsetting source movements must not pass as reconciled merely because net clearing is zero.
    import books
    with tx() as db:
        j1=books.post(db,'test','offset-in','2026-09-29',[books.line('1120',1000),books.line('4200',credit=1000)],'test','Synthetic offset inflow')
        j2=books.post(db,'test','offset-out','2026-09-29',[books.line('5200',1000),books.line('1120',credit=1000)],'test','Synthetic offset outflow')
    assert any('Individual bank movements' in b for b in get('controls/close?month=2026-09')['blockers'])
    for i,j in enumerate([j1,j2]):post('books/map-bank',{'journal_id':j['id'],'amount':'10','date':'2026-09-29','bank_reference':'OFFSET-TEST-'+str(i),'confirm':True})
    manual={'date':'2026-09-30','reference':'CAPITAL-TEST','memo':'Reviewed fixture','flow':'financing','confirm':True,'lines':[{'account':'1100','debit':'1000'},{'account':'3100','credit':'1000'}]};post('books/journal',manual);freeze=post('controls/close',{'month':'2026-09','note':'Administrative test freeze','confirm':True});saved=get('controls/close/'+freeze['id']);assert saved['snapshot']['report']['cash_flow']['closing']==100000;assert len(saved['sha'])==64;post('books/journal',{**manual,'reference':'BACKDATE','date':'2026-08-31'},422);post('books/journal',{**manual,'reference':'CURRENT','date':'2026-11-30'});assert get('controls/close/'+freeze['id'])==saved;post('controls/close',{'month':'2026-09','note':'Duplicate','confirm':True},422)
    grant=post('controls/accountants',{'name':'Synthetic accountant','email':'ca@example.test','start':'2026-10-01','end':'2026-11-30','expires':'2026-12-31','purpose':'Board book review','confirm':True});p=TestClient(a.app);assert p.get('/api/accounts/state').status_code==401;post('accounts/start',{'email':grant['email']},client=p,headers={});post('accounts/verify',{'code':otp()},client=p,headers={});d=get('accounts/state',p);assert d['balance_sheet']['balanced'] and all(set(j)=={'date','source','lines'} for j in d['journals']);assert all(set(l)=={'account','debit','credit'} for j in d['journals'] for l in j['lines']);assert p.get('/api/accounts/state?start=2026-09-01&end=2026-11-30').status_code==403;assert p.get('/api/accounts/trial-balance.csv').status_code==200;assert p.get('/api/accounts/trial-balance.csv?start=2026-09-01&end=2026-11-30').status_code==403;assert p.get('/api/state').status_code==401;assert p.get('/api/portal/state').status_code==401;assert p.post('/api/books/journal',json=manual,headers={'X-CSRF-Token':d['csrf']}).status_code==401
    if os.getenv('CAPTURE_R04')=='1':
        import base64
        from playwright.sync_api import sync_playwright
        bridge='''<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>'''
        def browser_page(browser,client,path):
            page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            def call(path,method,headers,body):
                r=client.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
            html=client.get(path).text.replace('/brand-logo','data:image/png;base64,'+base64.b64encode((a.ROOT/'static/logo.png').read_bytes()).decode()).replace('<head>','<head>'+bridge,1);page.expose_function('testApi',call);page.set_content(html,wait_until='domcontentloaded');return page,errors
        with sync_playwright() as play:
            browser=play.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']);page,errors=browser_page(browser,c,'/');page.locator('.quietmetric').first.wait_for();page.wait_for_timeout(4900)
            for width in (1440,768,390,320):
                page.set_viewport_size({'width':width,'height':900})
                for view in ('legal','controls','settlements'):
                    page.evaluate('go('+repr(view)+')');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,view)
            page.set_viewport_size({'width':1440,'height':900});page.evaluate("go('legal')");page.wait_for_timeout(500);page.screenshot(path='/mnt/data/Hue_Cycle_R04_Legal.png');page.evaluate("go('controls')");page.wait_for_timeout(500);page.screenshot(path='/mnt/data/Hue_Cycle_R04_Assurance.png');assert not errors,errors
            q,qe=browser_page(browser,p,'/accounts');q.get_by_role('heading',name='Trial balance').wait_for();q.select_option('#appearance','dark');q.screenshot(path='/mnt/data/Hue_Cycle_R04_Accountant.png');
            for width in (1440,768,390,320):q.set_viewport_size({'width':width,'height':900});assert q.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
            assert not qe,qe;browser.close()
    post('controls/accountants/'+grant['id']+'/revoke',{'confirm':True});assert p.get('/api/accounts/state').status_code==401
    print('R04 legal, freeze, accountant and responsive checks passed')
