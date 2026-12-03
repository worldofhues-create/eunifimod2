import os, tempfile, hashlib, secrets, re, io
from pathlib import Path
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='a'*64;os.environ['ADMIN_EMAIL']='admin@example.test';pw='not-a-real-test-password';salt=b'0'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ['ISSUER_NAME']='Hue Cycle Labs / TEST';os.environ['ISSUER_ADDRESS']='Test address';os.environ['ISSUER_EMAIL']='billing@example.test';os.environ['ISSUER_PAN']='TEST-ONLY';os.environ['INVOICE_START']='41'
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfReader
import app as a
from engine import calculate, money, Invalid, month_date
from store import tx,all_of

def test_complete_flow(monkeypatch):
    out=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:out.append(args))
    c=TestClient(a.app)
    assert c.get('/api/state').status_code==401
    assert c.get('/').text.find('PRIVATE ACCESS')!=-1
    assert c.post('/api/auth/start',json={'email':'admin@example.test','password':'wrong'}).status_code==401
    assert c.post('/api/auth/start',json={'email':'admin@example.test','password':pw}).status_code==200
    assert c.get('/api/state').status_code==401
    code=re.search(r'\b(\d{6})\b',out[-1][2]).group(1)
    assert c.post('/api/auth/verify',json={'code':code}).status_code==200
    token=c.get('/api/session').json()['csrf'];h={'X-CSRF-Token':token}
    assert c.post('/api/expenses',json={}).status_code==403
    assert c.get('/').text.find('Private finance workspace')!=-1
    now=a.today().isoformat();month=now[:7]
    doc=Document();quotes={'party':'Test Client signed contract','fee':'Monthly professional fee INR 340000','duration':'Agreement for the current calendar month','billing':'Recurring monthly billing on selected date','salary':'Gross monthly salary INR 50000'}
    for quote in quotes.values():doc.add_paragraph(quote)
    b=io.BytesIO();doc.save(b)
    result=c.post('/api/contracts',headers=h,files={'file':('contract.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert result.status_code==200,result.text
    contract=result.json();ev=lambda keys:{k:{'page':1,'quote':quotes[k]} for k in keys}
    d={'contract_id':contract['id'],'name':'Test Client','email':'client@example.test','base':'340000','gst_rate':'0','tds_rate':'1','tax_basis':'TEST only; manual CA-approved classification required for production','start':month+'-01','end':a.month_date(month,31).isoformat(),'frequency':'recurring','months':[month],'billing_day':int(now[-2:]),'due_days':0,'description':'Test professional services','approved':True,'evidence':ev(['party','fee','duration','billing'])}
    bad={**d,'evidence':{**d['evidence'],'fee':{'page':1,'quote':'fabricated unsupported amount'}}};assert c.post('/api/clients',headers=h,json=bad).status_code==422
    r=c.post('/api/clients',headers=h,json=d);assert r.status_code==200,r.text;client=r.json()
    assert a.run_schedule()==1;assert a.run_schedule()==0
    inv=c.get('/api/state').json()['invoice'][0];assert inv['expected_net']==33660000 and inv['gross']==34000000
    assert c.get('/api/invoices/'+inv['id']+'/pdf').status_code==200
    r=c.post('/api/invoices/'+inv['id']+'/issue',headers=h,json={'confirm':True});assert r.status_code==200,r.text
    assert c.post('/api/invoices/'+inv['id']+'/issue',headers=h,json={'confirm':True}).status_code==422
    pdf=c.get('/api/invoices/'+inv['id']+'/pdf').content;assert len(PdfReader(io.BytesIO(pdf)).pages)==1
    Path('/tmp/hcf-invoice-test.pdf').write_bytes(pdf)
    p={'invoice_id':inv['id'],'amount':'330000','tds':'3400','received_date':now,'mode':'bank','reference':'TEST-UTR-1'}
    r=c.post('/api/payments',headers=h,json=p);assert r.status_code==200,r.text;pay=r.json();assert c.post('/api/payments',headers=h,json=p).status_code==422
    r=c.post('/api/payments/'+pay['id']+'/confirm',headers=h,json={'confirm':True,'note':'Test funds and withholding verified; carry forward for review','defer':True});assert r.status_code==200,r.text;receipt=r.json()
    inv=c.get('/api/state').json()['invoice'][0];assert inv['expected_balance']==660000 and inv['balance']==660000 and inv['deferred']
    pdf=c.get('/api/files/'+receipt['pdf_id']).content;assert len(PdfReader(io.BytesIO(pdf)).pages)==1;Path('/tmp/hcf-receipt-test.pdf').write_bytes(pdf)
    assert c.post('/api/payments/'+pay['id']+'/confirm',headers=h,json={'confirm':True,'note':'Duplicate'}).status_code==422
    e={'contract_id':contract['id'],'name':'Test Employee','email':'employee@example.test','gross':'50000','start':month+'-01','approved':True,'evidence':ev(['party','salary','duration'])};r=c.post('/api/employees',headers=h,json=e);assert r.status_code==200,r.text
    r=c.post('/api/payroll',headers=h,json={'employee_id':r.json()['id'],'period':month,'earnings':'1000','deductions':'2000','reimbursements':'500','reason':'Test approved attendance and deductions'});assert r.status_code==200,r.text;payroll=r.json();assert payroll['net']==4950000
    assert c.post('/api/payroll/'+payroll['id']+'/paid',headers=h,json={'confirm':True,'paid_date':now,'reference':'TEST-SAL'}).status_code==422
    assert c.post('/api/payroll/'+payroll['id']+'/approve',headers=h,json={'confirm':True}).status_code==200
    r=c.post('/api/payroll/'+payroll['id']+'/paid',headers=h,json={'confirm':True,'paid_date':now,'reference':'TEST-SAL'});assert r.status_code==200,r.text
    pdf=c.get('/api/files/'+r.json()['pdf_id']).content;assert len(PdfReader(io.BytesIO(pdf)).pages)==1;Path('/tmp/hcf-payslip-test.pdf').write_bytes(pdf)
    # Actual accounting and portal isolation across two authenticated customers.
    report=c.get('/api/cfo/monthly',params={'month':month}).json();assert report['debits']==report['credits'];assert report['balance_sheet']['balanced'];assert report['client_ar'][client['id']]==660000
    assert report['pnl']['income']==0  # advance invoice is deferred, not earned
    assert report['cash_flow']['closing']==0 and report['cash_flow']['unmapped']==28050000
    rec={'invoice_id':inv['id'],'date':now,'amount':'340000','reference':'accept-01','evidence':'Verified deliverable acceptance TEST','confirm':True}
    assert c.post('/api/books/recognise',headers=h,json=rec).status_code==200
    assert c.post('/api/books/recognise',headers=h,json={**rec,'reference':'accept-02'}).status_code==422
    journal=c.get('/api/books',params={'start':month+'-01','end':now}).json()['journals'];rj=next(j for j in journal if j['source']=='receipt');mj={'journal_id':rj['id'],'amount':'330000','bank_reference':'BANK-TEST','date':now,'confirm':True}
    assert c.post('/api/books/map-bank',headers=h,json=mj).status_code==200
    assert c.post('/api/books/map-bank',headers=h,json=mj).status_code==422
    manual={'date':now,'reference':'MAN-01','memo':'Verified test capital','flow':'financing','confirm':True,'lines':[{'account':'1100','debit':'1000'},{'account':'3100','credit':'1000'}]}
    assert c.post('/api/books/journal',headers=h,json={**manual,'lines':[{'account':'1100','debit':'1001'},{'account':'3100','credit':'1000'}]}).status_code==422
    j=c.post('/api/books/journal',headers=h,json=manual);assert j.status_code==200,j.text
    assert c.post('/api/books/reverse',headers=h,json={'journal_id':j.json()['id'],'date':now,'reason':'Verified reversal','confirm':True}).status_code==200
    assert c.post('/api/books/reverse',headers=h,json={'journal_id':j.json()['id'],'date':now,'reason':'Duplicate reversal','confirm':True}).status_code==422
    report=c.get('/api/cfo/monthly',params={'month':month}).json();assert report['pnl']['income']==34000000 and report['cash_flow']['closing']==33000000 and report['balance_sheet']['balanced']
    other=c.post('/api/clients',headers=h,json={**d,'name':'Other Test Client','email':'other@example.test'}).json();assert 'id' in other,other
    other_invoice=c.post('/api/invoices',headers=h,json={'client_id':other['id'],'issue_date':now,'due_date':now,'period':month}).json();assert c.post('/api/invoices/'+other_invoice['id']+'/issue',headers=h,json={'confirm':True}).status_code==200
    other_invoice=next(i for i in c.get('/api/state').json()['invoice'] if i['id']==other_invoice['id'])
    for cust in (client,other):assert c.post('/api/clients/'+cust['id']+'/portal',headers=h,json={'enabled':True,'confirm':True}).status_code==200
    def customer_signin(addr):
        p=TestClient(a.app);assert p.get('/api/portal/state').status_code==401
        assert p.post('/api/portal/start',json={'email':addr}).status_code==200
        code=re.search(r'\b(\d{6})\b',out[-1][2]).group(1);assert p.post('/api/portal/verify',json={'code':code}).status_code==200
        return p
    portal=customer_signin(client['email']);pd=portal.get('/api/portal/state').json();ph={'X-CSRF-Token':pd['csrf']};assert len(pd['invoices'])==1 and pd['totals']['balance']==660000 and pd['ledger_reconciled'];assert pd['contract']['pdf_id'] is None
    assert portal.get('/api/state').status_code==401
    assert portal.get('/api/portal/files/'+other_invoice['pdf_id']).status_code==404
    assert portal.get('/api/portal/files/'+receipt['pdf_id']).status_code==200
    assert portal.get('/api/portal/statement.csv',params={'start':month+'-01','end':now}).status_code==200
    ps=portal.get('/api/portal/statement.pdf',params={'start':month+'-01','end':now});assert ps.status_code==200 and len(PdfReader(io.BytesIO(ps.content)).pages)==1;Path('/tmp/hcf-customer-statement.pdf').write_bytes(ps.content)
    snap=c.post('/api/cfo/snapshot',headers=h,json={'month':month,'confirm':True});assert snap.status_code==200,snap.text;snap=snap.json();sid=snap['id']
    assert c.post('/api/cfo/snapshot',headers=h,json={'month':month,'confirm':True}).json()['id']==sid
    pdfsnap=c.get('/api/cfo/snapshots/'+sid+'.pdf');assert pdfsnap.status_code==200,pdfsnap.text;assert len(PdfReader(io.BytesIO(pdfsnap.content)).pages)>=1;Path('/tmp/hcf-cfo-snapshot.pdf').write_bytes(pdfsnap.content)
    jsnap=c.get('/api/cfo/snapshots/'+sid+'.json');assert jsnap.status_code==200 and jsnap.json()['sha']==snap['sha'];assert portal.get('/api/cfo/snapshots/'+sid+'.json').status_code==401
    proof={'invoice_id':inv['id'],'amount':'100','tds':'0','received_date':now,'mode':'bank','reference':'CUSTOMER-PROOF'}
    assert portal.post('/api/portal/payment-proof',headers=ph,data={**proof,'invoice_id':other_invoice['id']},files={'file':('proof.pdf',pdf,'application/pdf')}).status_code==404
    pp=portal.post('/api/portal/payment-proof',headers=ph,data=proof,files={'file':('proof.pdf',pdf,'application/pdf')});assert pp.status_code==200,pp.text
    assert portal.get('/api/portal/state').json()['totals']['balance']==660000  # reported, not paid
    if os.getenv('CAPTURE_PORTAL')=='1':
        import base64
        from playwright.sync_api import sync_playwright
        markup=portal.get('/portal').text.replace('/brand-logo','data:image/png;base64,'+base64.b64encode((a.ROOT/'static/logo.png').read_bytes()).decode())
        markup=markup.replace('<head>', '<head><script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||"GET",opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}}</script>',1)
        def bridge(path,method,headers,body):
            rr=portal.request(method,path,headers=headers,content=body if isinstance(body,str) else None);return {'status':rr.status_code,'body':rr.json()}
        with sync_playwright() as browser_tools:
            browser=browser_tools.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':390,'height':844});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('testApi',bridge);page.set_content(markup,wait_until='domcontentloaded');page.get_by_role('heading',name='Every value, accounted for.').wait_for();page.select_option('#appearance','dark');page.screenshot(path='/mnt/data/Hue_Cycle_Finance_R02_Customer.png');
            for width in (320,390,768,1440):
                page.set_viewport_size({'width':width,'height':844});page.get_by_role('button',name='Statements',exact=True).click();page.get_by_role('heading',name='Customer ledger').wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.get_by_role('button',name='Invoices',exact=True).click();page.get_by_role('heading',name='Issued invoices').wait_for();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1');page.get_by_role('button',name='Overview',exact=True).click()
            assert not errors,errors;browser.close()
    assert c.post('/api/clients/'+client['id']+'/portal',headers=h,json={'enabled':False,'confirm':True}).status_code==200
    assert portal.get('/api/portal/state').status_code==401
    # Provider calls are mocked, signatures and all actual application mutations are exercised.
    import hmac,json
    other_portal=customer_signin(other['email']);oh={'X-CSRF-Token':other_portal.get('/api/portal/state').json()['csrf']}
    monkeypatch.setenv('RAZORPAY_TEST_ENABLED','1');monkeypatch.setenv('RAZORPAY_KEY_ID','rzp_test_example');monkeypatch.setenv('RAZORPAY_KEY_SECRET','test');monkeypatch.setenv('RAZORPAY_WEBHOOK_SECRET','test-webhook')
    external={}
    def fake_razor(method,path,data=None):
        if method=='POST':external.update(data);return {'id':'plink_Test1','short_url':'https://rzp.io/i/test','amount':data['amount'],'currency':'INR'}
        if path.startswith('payments/'):return {'id':'pay_Test1','status':'captured','currency':'INR','amount':external['amount'],'amount_refunded':0}
        return {'id':'plink_Test1','reference_id':external['reference_id'],'status':'paid','payments':[{'payment_id':'pay_Test1'}]}
    monkeypatch.setattr(a,'razor_request',fake_razor)
    rr=other_portal.post('/api/portal/invoices/'+other_invoice['id']+'/payment-link',headers=oh,json={});assert rr.status_code==200,rr.text
    event=json.dumps({'event':'payment_link.paid','payload':{'payment_link':{'entity':{'id':'plink_Test1'}},'payment':{'entity':{'id':'pay_Test1'}}}}).encode();wh={'X-Razorpay-Signature':hmac.new(b'test-webhook',event,hashlib.sha256).hexdigest(),'X-Razorpay-Event-Id':'test-event'}
    assert c.post('/api/webhooks/razorpay',content=event,headers={**wh,'X-Razorpay-Signature':'bad'}).status_code==401
    rr=c.post('/api/webhooks/razorpay',content=event,headers=wh);assert rr.status_code==200,rr.text;assert rr.json()['status']=='confirmed_test'
    assert c.post('/api/webhooks/razorpay',content=event,headers=wh).json()['status']=='duplicate'
    assert c.post('/api/webhooks/razorpay',content=event,headers={**wh,'X-Razorpay-Event-Id':'new-event'}).json()['status']=='duplicate_payment'
    assert other_portal.get('/api/portal/state').json()['totals']['balance']==0
    # R04 settlement: statement credit + fee/tax = verified captured amount.
    state=c.get('/api/controls').json();capture=state['captures'][0];gross=capture['amount'];net=gross-60000
    def p4(path,d,status=200):
        r=c.post('/api/'+path,headers=h,json=d);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    p4('banking/import',{'source':'Synthetic gateway statement','csv':f'date,reference,credit,debit,description\n{now},SETTLE-UTR,{net/100:.2f},0,Test settlement','confirm':True});line=next(x for x in c.get('/api/banking').json()['lines'] if x['reference']=='SETTLE-UTR');data={'reference':'setl_Test1','line_id':line['id'],'payment_ids':[capture['id']],'fee':'500','fee_tax':'100','evidence':'Reviewed synthetic settlement statement','confirm':True};p4('controls/settlements',{**data,'fee':'501'},422);settled=p4('controls/settlements',data);assert settled['net']==net and settled['gross']==gross;p4('controls/settlements',data,422);p4('controls/settlements',{**data,'reference':'setl_duplicate'},422);report=c.get('/api/cfo/monthly',params={'month':month}).json();assert next(x['closing'] for x in report['trial_balance'] if x['account']=='1130')==0;assert next(x['closing'] for x in report['trial_balance'] if x['account']=='5300')==60000;assert report['balance_sheet']['balanced'];assert not c.get('/api/controls').json()['captures']
    assert c.get('/api/cfo/snapshots/'+sid+'.json').json()==jsnap.json()
    assert other_portal.get('/api/portal/files/'+receipt['pdf_id']).status_code==404
    assert a.deliver_outbox()==0
    assert c.post('/api/auth/logout',headers=h,json={}).status_code==200
    assert c.get('/api/state').status_code==401
    assert c.get('/api/files/'+receipt['pdf_id']).status_code==401

def test_math():
    assert calculate(money('340000'),0,100)=={'base':34000000,'gst':0,'gross':34000000,'expected_tds':340000,'expected_net':33660000}
    assert calculate(money('1000'),1800,200)['expected_net']==116000
    assert month_date('2028-02',31).day==29
