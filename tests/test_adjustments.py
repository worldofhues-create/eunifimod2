"""R05 end-to-end synthetic workflows; no real bank or provider access."""
import os,tempfile,hashlib,re,io
from datetime import date
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='e'*64;os.environ['ADMIN_EMAIL']='adjustments@example.test';pw='adjustments-fixture-password';salt=b'4'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ.update(ISSUER_NAME='Hue Cycle / TEST',ISSUER_ADDRESS='Synthetic',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='TEST')
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfReader
from store import tx,all_of,by_ref
import app as a


def test_credit_refund_group_and_history(monkeypatch):
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args));monkeypatch.setattr(a,'today',lambda:date(2026,10,31));c=TestClient(a.app)
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    assert c.get('/api/adjustments').status_code==401
    assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200;h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,json=d,headers=headers);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
    quotes={'party':'Synthetic commercial client agreement','fee':'Fixed service fee INR 1000','duration':'Approved fixture agreement dates','billing':'One-time professional services charge'};doc=Document()
    for v in quotes.values():doc.add_paragraph(v)
    b=io.BytesIO();doc.save(b);r=c.post('/api/contracts',headers=h,files={'file':('fixture.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert r.status_code==200,r.text
    terms={'contract_id':r.json()['id'],'name':'Synthetic client','email':'client@example.test','base':'1000','gst_rate':'0','tds_rate':'0','tax_basis':'Synthetic zero tax only','start':'2026-10-01','end':'2026-12-31','frequency':'once','months':[],'billing_day':31,'due_days':15,'description':'Original services','approved':True,'evidence':{k:{'page':1,'quote':v} for k,v in quotes.items()}}
    cl=post('clients',terms);other=post('clients',{**terms,'name':'Other synthetic client','email':'other@example.test'});tds_client=post('clients',{**terms,'name':'TDS fixture','email':'tds@example.test','tds_rate':'1'})
    def invoice(client):
        inv=post('invoices',{'client_id':client['id'],'issue_date':a.today().isoformat(),'due_date':'2026-12-31','period':a.today().strftime('%Y-%m')});return post('invoices/'+inv['id']+'/issue',{'confirm':True})
    inv=invoice(cl);other_inv=invoice(other);tds_inv=invoice(tds_client);original=c.get('/api/invoices/'+inv['id']+'/pdf').content
    def pay(i,amount,ref,dt='2026-10-31',confirm=True):
        p=post('payments',{'invoice_id':i['id'],'amount':amount,'tds':'0','received_date':dt,'mode':'bank','reference':ref})
        return post('payments/'+p['id']+'/confirm',{'confirm':True,'note':'Synthetic verified funds'}) if confirm else p
    p1=pay(inv,'400','SOURCE-1');p2=pay(inv,'300','SOURCE-2');bad=pay(inv,'50','WRONG-PROOF',confirm=False)
    post('adjustments/payments/'+bad['id']+'/reject',{'confirm':True,'reason':'Evidence is not this invoice'});post('payments/'+bad['id']+'/confirm',{'confirm':True,'note':'Cannot confirm rejected proof'},422);post('adjustments/payments/'+p1['id']+'/reject',{'confirm':True,'reason':'Already posted'},422)
    post('books/recognise',{'invoice_id':inv['id'],'date':'2026-10-31','amount':'800','reference':'WORK-1','evidence':'Synthetic approved delivery','confirm':True})
    post('banking/import',{'source':'Synthetic primary statement','csv':'date,reference,credit,debit,description\n2026-10-31,GROUP-1,700,0,Combined receipts\n','confirm':True});bank=get('banking');line=bank['lines'][0]
    with tx() as db:ids=[by_ref(db,'journal','receipt:'+p['id'])['id'] for p in (p1,p2)]
    group={'line_id':line['id'],'journal_ids':ids,'evidence':'Verified aggregate bank credit and remittance','confirm':True};post('banking/group-match',{**group,'journal_ids':[ids[0],ids[0]]},422);g=post('banking/group-match',group);post('banking/group-match',group,422);post('books/map-bank',{'date':'2026-10-31','journal_id':g['posting_id'],'amount':'700','bank_reference':'FALSE-MAP','confirm':True},422)
    monkeypatch.setattr(a,'today',lambda:date(2026,11,30));october=get('cfo/monthly?month=2026-10');assert october['ar_control']['reconciled'] and october['pnl']['income']==80000 and october['cash_flow']['closing']==70000
    review=get('controls/close?month=2026-10');assert not review['blockers'],review['blockers'];freeze=post('controls/close',{'month':'2026-10','note':'Synthetic historical freeze','confirm':True});frozen=get('controls/close/'+freeze['id'])
    post('banking/import',{'source':'Late unmatched statement','csv':'date,reference,credit,debit,description\n2026-10-30,LATE-NEW,10,0,Unexpected historic movement\n','confirm':True},422)
    def credit(i,amount,ref,status=200,evidence=None):
        # Synthetic approval documents only, no actual customer data.
        pdf=evidence or a.pdf_render(a.base_doc('Test authority',ref,'2026-11-30','Synthetic','2026-11','Fixture approval',[], 'Approved test amount',int(float(amount)*100)))
        r=c.post('/api/adjustments/credits',headers=h,data={'invoice_id':i['id'],'amount':amount,'reference':ref,'reason':'Synthetic authorised fee reduction','confirm':'yes'},files={'file':('approval.pdf',pdf,'application/pdf')});assert r.status_code==status,(r.status_code,r.text);return r.json()
    credit(tds_inv,'100','TAX-BLOCK',422);credit(inv,'1001','EXCEEDS',422);credit(inv,'100','MALFORMED',422,b'%PDF-invalid')
    note=credit(inv,'500','AUTH-001');assert note['ar_credit']==30000 and note['refund_due']==20000 and note['deferred_reversal']==20000 and note['revenue_reversal']==30000
    assert c.get('/api/invoices/'+inv['id']+'/pdf').content==original;assert len(PdfReader(io.BytesIO(c.get('/api/files/'+note['pdf_id']).content)).pages)==1
    credit(inv,'10','AUTH-001',422);credit(inv,'501','TOO-MUCH',422);post('books/recognise',{'invoice_id':inv['id'],'date':'2026-11-30','amount':'1','reference':'LATE-WORK','evidence':'No remaining deferred amount','confirm':True},422)
    data=get('cfo/monthly?month=2026-11');assert data['ar_control']['reconciled'] and data['refund_control']=={'book':20000,'subledger':20000,'reconciled':True};assert data['pnl']['income']==-30000 and data['balance_sheet']['balanced'];assert get('controls/close/'+freeze['id'])==frozen;assert get('cfo/monthly?month=2026-10')['receivables']==october['receivables']
    # Unpaid invoice credit consumes AR; subsequent receipt must not restore the credited amount.
    other_note=credit(other_inv,'100','AUTH-OTHER');assert other_note['ar_credit']==10000 and other_note['refund_due']==0
    post('payments',{'invoice_id':other_inv['id'],'amount':'900','tds':'0','received_date':'2026-10-31','mode':'bank','reference':'BACKDATE'},422)
    pay(other_inv,'900','OTHER-PAY','2026-11-30');assert next(x for x in get('state')['invoice'] if x['id']==other_inv['id'])['balance']==0
    post('banking/import',{'source':'Synthetic refunds','csv':'date,reference,credit,debit,description\n2026-11-30,REFUND-1,0,125,Verified refund\n2026-11-30,REFUND-2,0,75,Remaining refund\n','confirm':True});lines={x['reference']:x for x in get('banking')['lines']}
    request={'credit_id':note['id'],'line_id':lines['REFUND-1']['id'],'amount':'125','evidence':'Reviewed beneficiary and bank evidence','confirm':True};post('adjustments/refunds',{**request,'amount':'126'},422);p=post('adjustments/refunds',request);post('adjustments/refunds',request,422);assert len(PdfReader(io.BytesIO(c.get('/api/files/'+p['pdf_id']).content)).pages)==1
    assert get('cfo/monthly?month=2026-11')['refund_control']['book']==7500
    post('adjustments/refunds',{**request,'line_id':lines['REFUND-2']['id'],'amount':'75'});data=get('cfo/monthly?month=2026-11');assert data['refund_control']=={'book':0,'subledger':0,'reconciled':True} and data['ar_control']['reconciled'];assert data['cash_flow']['closing']==50000 and data['balance_sheet']['balanced'];assert data['debits']==data['credits']
    def portal(client):
        post('clients/'+client['id']+'/portal',{'enabled':True,'share_contract':False,'confirm':True});p=TestClient(a.app);post('portal/start',{'email':client['email']},client=p,headers={});post('portal/verify',{'code':otp()},client=p,headers={});return p
    p=portal(cl);q=portal(other);pd=get('portal/state',p);assert pd['ledger_reconciled'] and pd['totals']['balance']==0 and pd['credited']==50000 and pd['refund_open']==0 and pd['refunded']==20000;assert len(pd['credit_notes'])==1 and len(pd['refunds'])==2;assert all('evidence_id' not in x and 'authority' not in x for x in pd['credit_notes']);assert p.get('/api/portal/files/'+note['pdf_id']).status_code==200;assert p.get('/api/portal/files/'+note['evidence_id']).status_code==404;assert q.get('/api/portal/files/'+note['pdf_id']).status_code==404;assert q.get('/api/portal/files/'+other_note['pdf_id']).status_code==200;assert p.get('/api/adjustments').status_code==401;csv=p.get('/api/portal/statement.csv?start=2026-10-01&end=2026-11-30');assert csv.status_code==200 and note['ref'] in csv.text;export=p.get('/api/portal/adjustments.csv?start=2026-11-01&end=2026-11-30');assert export.status_code==200 and note['ref'] in export.text and other_note['ref'] not in export.text;assert len(PdfReader(io.BytesIO(p.get('/api/portal/statement.pdf?start=2026-10-01&end=2026-11-30').content)).pages)>=1
    # Provider sandbox verification: refund is fetched, never created by Finance.
    import hmac,json
    gateway=post('clients',{**terms,'name':'Gateway test fixture','email':'gateway@example.test'});gi=invoice(gateway);pg=portal(gateway);gh={'X-CSRF-Token':get('portal/state',pg)['csrf']}
    monkeypatch.setenv('RAZORPAY_TEST_ENABLED','1');monkeypatch.setenv('RAZORPAY_KEY_ID','rzp_test_example');monkeypatch.setenv('RAZORPAY_KEY_SECRET','test');monkeypatch.setenv('RAZORPAY_WEBHOOK_SECRET','test-webhook')
    ext={'refunded':0,'refund_status':'pending','refund_amount':15000,'refund_payment':'pay_R05Test'};calls=[]
    def fake(method,path,data=None):
        calls.append((method,path))
        if method=='POST' and path=='payment_links':ext.update(data);return {'id':'plink_R05Test','short_url':'https://rzp.io/i/test','amount':data['amount'],'currency':'INR'}
        assert method=='GET',('Unexpected external mutation',method,path)
        if path.startswith('refunds/'):return {'id':path.split('/')[-1],'entity':'refund','amount':ext['refund_amount'],'payment_id':ext['refund_payment'],'currency':'INR','status':ext['refund_status'],'created_at':1795990000}
        if path.startswith('payments/'):return {'id':'pay_R05Test','status':'captured','amount':ext['amount'],'currency':'INR','amount_refunded':ext['refunded']}
        return {'id':'plink_R05Test','reference_id':ext['reference_id'],'status':'paid','payments':[{'payment_id':'pay_R05Test'}]}
    monkeypatch.setattr(a,'razor_request',fake);post('portal/invoices/'+gi['id']+'/payment-link',{},client=pg,headers=gh)
    credit(gi,'10','UNRESOLVED-GATEWAY',422)
    event=json.dumps({'event':'payment_link.paid','payload':{'payment_link':{'entity':{'id':'plink_R05Test'}},'payment':{'entity':{'id':'pay_R05Test'}}}}).encode();wh={'X-Razorpay-Signature':hmac.new(b'test-webhook',event,hashlib.sha256).hexdigest(),'X-Razorpay-Event-Id':'r05-capture'};rr=c.post('/api/webhooks/razorpay',content=event,headers=wh);assert rr.status_code==200,rr.text
    capture=get('controls')['captures'][0];gn=credit(gi,'150','GATEWAY-REFUND-1');assert gn['test_only'] and gn['refund_due']==15000
    req={'credit_id':gn['id'],'payment_id':capture['id'],'provider_refund_id':'rfnd_R05One','evidence':'Verified sandbox evidence','confirm':True};post('adjustments/gateway-refunds',req,422);ext.update(refund_status='processed',refund_payment='pay_Wrong',refunded=15000);post('adjustments/gateway-refunds',req,422);ext.update(refund_payment='pay_R05Test');gr=post('adjustments/gateway-refunds',req);assert gr['mode']=='razorpay_test';post('adjustments/gateway-refunds',req,422);assert get('controls')['gateway_refunds'][0]['id']==gr['id']
    post('banking/import',{'source':'Gateway credit fixture','csv':'date,reference,credit,debit,description\n2026-11-30,GATEWAY-NET,830,0,Net captured less refund and charges\n','confirm':True});gl=next(x for x in get('banking')['lines'] if x['reference']=='GATEWAY-NET');st={'reference':'setl_R05Net','line_id':gl['id'],'payment_ids':[capture['id']],'refund_ids':[gr['id']],'fee':'20','fee_tax':'0','evidence':'Reviewed test settlement','confirm':True};post('controls/settlements',{**st,'refund_ids':[]},422);settled=post('controls/settlements',st);assert settled['net']==83000 and settled['refunds']==15000
    gn2=credit(gi,'100','GATEWAY-REFUND-2');ext.update(refund_amount=10000,refunded=25000);gr2=post('adjustments/gateway-refunds',{**req,'credit_id':gn2['id'],'provider_refund_id':'rfnd_R05Two'});post('banking/import',{'source':'Gateway debit fixture','csv':'date,reference,credit,debit,description\n2026-11-30,GATEWAY-DEBIT,0,105,Refund plus charges\n','confirm':True});gl2=next(x for x in get('banking')['lines'] if x['reference']=='GATEWAY-DEBIT');st2={**st,'reference':'setl_R05Debit','line_id':gl2['id'],'payment_ids':[],'refund_ids':[gr2['id']],'fee':'5'};settled2=post('controls/settlements',st2);assert settled2['net']==-10500;post('controls/settlements',{**st2,'reference':'setl_R05Duplicate'},422)
    data=get('cfo/monthly?month=2026-11');assert data['refund_control']['reconciled'] and data['ar_control']['reconciled'] and data['balance_sheet']['balanced'];assert next(x['closing'] for x in data['trial_balance'] if x['account']=='1130')==0;assert next(x['closing'] for x in data['trial_balance'] if x['account']=='5300')==2500;assert data['cash_flow']['closing']==122500;assert not get('controls')['gateway_refunds'] and not get('controls')['captures'];assert all(method=='GET' for method,path in calls if path!='payment_links')
    assert get('portal/state',pg)['refunded']==25000;assert p.get('/api/portal/files/'+gr['pdf_id']).status_code==404
    if os.getenv('CAPTURE_R05')=='1':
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
                for view in ('adjustments','payments','banking','settlements'):
                    page.evaluate('go('+repr(view)+')');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,view)
            page.set_viewport_size({'width':1440,'height':900});page.evaluate("go('adjustments')");page.wait_for_timeout(350);page.screenshot(path='/mnt/data/Hue_Cycle_R05_Adjustments.png');page.evaluate("go('settlements')");page.wait_for_timeout(350);page.screenshot(path='/mnt/data/Hue_Cycle_R05_Settlements.png');assert not errors,errors
            q,qe=browser_page(browser,p,'/portal');q.get_by_role('button',name='Invoices',exact=True).wait_for();q.get_by_role('button',name='Invoices',exact=True).click();q.get_by_role('heading',name='Commercial credits').wait_for();q.set_viewport_size({'width':390,'height':900});q.screenshot(path='/mnt/data/Hue_Cycle_R05_Customer.png',full_page=True)
            for width in (1440,768,390,320):q.set_viewport_size({'width':width,'height':900});assert q.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
            assert not qe,qe;browser.close()
