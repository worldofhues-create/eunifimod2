"""Independent synthetic R03/R04 fixture, run in a fresh process."""
import os,tempfile,hashlib,re,io
from pathlib import Path
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='c'*64;os.environ['ADMIN_EMAIL']='ops@example.test';pw='only-test-password-for-ops';salt=b'2'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ.update(ISSUER_NAME='Hue Cycle / TEST',ISSUER_ADDRESS='Synthetic address',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='TEST')
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfReader
import app as a
from store import tx, all_of

def test_operations(monkeypatch):
    out=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:out.append(args));c=TestClient(a.app);now=a.today().isoformat();month=now[:7];start=month+'-01';end=a.month_date(month,31).isoformat()
    def otp():return re.search(r'\b(\d{6})\b',out[-1][2]).group(1)
    assert c.get('/api/operations').status_code==401
    assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200
    h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    def post(path,d,expected=200,client=c,headers=h):
        r=client.post('/api/'+path,json=d,headers=headers);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,r.text;return r.json()
    doc=Document();quotes={'party':'Signed synthetic services agreement','fee':'No fixed fee; approved unit rate plans only','duration':'Current calendar month term','billing':'Bill approved hourly effort and accepted milestones','rate':'Approved professional rate INR 2000 per hour','scope':'Project engineering and design milestone scope','milestone':'Milestone fixed fee INR 12000','salary':'Approved gross monthly salary INR 50000'}
    for q in quotes.values():doc.add_paragraph(q)
    buf=io.BytesIO();doc.save(buf);r=c.post('/api/contracts',headers=h,files={'file':('contract.docx',buf.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert r.status_code==200;r=r.json();contract=r['id']
    def ev(*keys):return {k:{'page':1,'quote':quotes[k]} for k in keys}
    client_d={'contract_id':contract,'name':'Synthetic client','email':'client@example.test','base':'0','gst_rate':'0','tds_rate':'1','tax_basis':'Test fixture only, no statutory conclusion','start':start,'end':end,'frequency':'advanced','months':[],'billing_day':1,'due_days':15,'description':'Engineering','approved':True,'evidence':ev('party','fee','duration','billing')}
    cl=post('clients',client_d);other=post('clients',{**client_d,'name':'Other synthetic client','email':'other@example.test'})
    post('invoices',{'client_id':cl['id'],'issue_date':now,'due_date':now,'period':month},422)
    assert a.run_schedule()==0
    svc=post('services',{'code':'DEV','name':'Engineering','unit':'hour','description':'Agreed engineering services','confirm':True});post('services',{'code':'DEV','name':'duplicate','unit':'hour','description':'dup','confirm':True},422)
    plan_d={'client_id':cl['id'],'service_id':svc['id'],'start':start,'end':end,'rate':'2000','ceiling':'5000','reference':'dev1','confirm':True,'evidence':ev('rate','scope')}
    plan=post('commercial/plans',plan_d);post('commercial/plans',{**plan_d,'reference':'overlap'},422);post('commercial/plans',{**plan_d,'client_id':other['id'],'evidence':{'rate':{'page':1,'quote':'fabricated fee quote'},'scope':ev('scope')['scope']}},422)
    milsvc=post('services',{'code':'DESIGN','name':'Design','unit':'milestone','description':'Accepted milestone','confirm':True});milplan=post('commercial/plans',{**plan_d,'service_id':milsvc['id'],'rate':'12000','ceiling':'12000','reference':'milestone','evidence':{'rate':ev('milestone')['milestone'],'scope':ev('scope')['scope']}})
    e_d={'contract_id':contract,'name':'Synthetic employee','email':'employee@example.test','gross':'50000','start':start,'approved':True,'evidence':ev('party','salary','duration')};e=post('employees',e_d);other_e=post('employees',{**e_d,'name':'Second employee','email':'other-employee@example.test'});post('work/cost-rates',{'employee_id':e['id'],'month':month,'hourly_cost':'500','capacity_minutes':9600,'basis':'Synthetic allocated labour cost','confirm':True});post('work/cost-rates',{'employee_id':other_e['id'],'month':month,'hourly_cost':'500','capacity_minutes':9600,'basis':'Synthetic allocated labour cost','confirm':True})
    assignment=post('work/assignments',{'employee_id':e['id'],'plan_id':plan['id'],'start':start,'end':end,'confirm':True});other_assignment=post('work/assignments',{'employee_id':other_e['id'],'plan_id':plan['id'],'start':start,'end':end,'confirm':True})
    for emp in [e,other_e]:post('employees/'+emp['id']+'/portal',{'confirm':True,'enabled':True})
    def sign_in(emp):
        p=TestClient(a.app);assert p.get('/api/people/state').status_code==401;post('people/start',{'email':emp['email']},client=p,headers={});post('people/verify',{'code':otp()},client=p,headers={});return p,{'X-CSRF-Token':get('people/state',p)['csrf']}
    p,ph=sign_in(e);q,qh=sign_in(other_e)
    assert p.get('/api/operations').status_code==401 and p.get('/api/portal/state').status_code==401
    assert len(get('people/state',p)['assignments'])==1
    assert p.get('/people').headers['Permissions-Policy'].endswith('geolocation=(self)')
    post('people/check-in',{'confirm':True,'location':{'latitude':10,'longitude':20,'accuracy':20}},422,p,ph)
    s=post('people/check-in',{'confirm':True},client=p,headers=ph);post('people/check-in',{'confirm':True},422,p,ph);post('people/check-out',{'confirm':True,'id':s['id']},404,q,qh)
    # Log out, reauthenticate and see the same server-persisted check-in.
    post('people/logout',{},client=p,headers=ph);p,ph=sign_in(e);assert get('people/state',p)['attendance'][0]['status']=='open';post('people/check-out',{'confirm':True,'id':s['id'],'location_consent':True,'location':{'latitude':10.123456,'longitude':20.123456,'accuracy':20}},client=p,headers=ph)
    assert get('people/state',p)['attendance'][0]['out_location']['latitude']==10.123
    td={'assignment_id':assignment['id'],'date':now,'start_min':540,'end_min':660,'break_minutes':30,'report':'Synthetic approved engineering work; internal details'}
    post('people/timesheets',{**td,'assignment_id':other_assignment['id']},404,p,ph);t=post('people/timesheets',td,client=p,headers=ph);post('people/timesheets',{**td,'start_min':600},422,p,ph);assert not get('people/state',q)['timesheets']
    bill={'plan_id':plan['id'],'month':month,'due_date':now,'confirm':True};post('commercial/bill',bill,422)
    post('work/timesheets/'+t['id']+'/review',{'decision':'approved','billable_minutes':91,'note':'Test evidence','confirm':True},422)
    approved=post('work/timesheets/'+t['id']+'/review',{'decision':'approved','billable_minutes':90,'note':'Test evidence','confirm':True});assert approved['allocated_cost']==75000
    assert 'allocated_cost' not in get('people/state',p)['timesheets'][0]
    inv=post('commercial/bill',bill);assert inv['base']==300000;post('commercial/bill',bill,422)
    post('invoices/'+inv['id']+'/issue',{'confirm':True});post('books/recognise',{'invoice_id':inv['id'],'date':now,'amount':'3000','reference':'actual-delivery','evidence':'Accepted test work','confirm':True})
    # Fee ceiling across subsequent billing batches.
    extra=post('people/timesheets',{**td,'start_min':780,'end_min':900,'break_minutes':0},client=p,headers=ph);post('work/timesheets/'+extra['id']+'/review',{'decision':'approved','billable_minutes':120,'note':'Test evidence','confirm':True});post('commercial/bill',bill,422)
    ms={'plan_id':milplan['id'],'date':now,'description':'Accepted test design','evidence':'Synthetic acceptance','confirm':True};post('commercial/milestones',ms);post('commercial/milestones',ms,422);mi=post('commercial/bill',{**bill,'plan_id':milplan['id']});assert mi['base']==1200000;post('commercial/bill',{**bill,'plan_id':milplan['id']},422)
    for x in [cl,other]:post('clients/'+x['id']+'/portal',{'confirm':True,'enabled':True})
    def cust(x):
        y=TestClient(a.app);post('portal/start',{'email':x['email']},client=y,headers={});post('portal/verify',{'code':otp()},client=y,headers={});return y
    customer=cust(cl);another=cust(other);w=get('portal/work',customer);assert w['services'][0]['approved_minutes']==210 and len(w['milestones'])==1;assert 'allocated_cost' not in str(w) and 'employee' not in str(w) and 'internal details' not in str(w);assert not get('portal/work',another)['services'];assert customer.get('/api/people/state').status_code==401
    # AP source postings and clearing; no manual posting directly to AP control.
    v=post('vendors',{'name':'Synthetic supplier','reference':'V1','email':'supplier@example.test','legal_reference':'Test identity evidence','confirm':True});bd={'vendor_id':v['id'],'reference':'INV-01','date':now,'due_date':now,'amount':'10000','description':'Test expense','evidence':'Verified no GST/TDS fixture','tax_treatment':'verified_no_gst_tds','confirm':True};post('payables/bills',{**bd,'tax_treatment':'gst'},422);b=post('payables/bills',bd);post('payables/bills',bd,422)
    pd={'bill_id':b['id'],'date':now,'amount':'4000','reference':'TEST-UTR','evidence':'Confirmed synthetic payment','confirm':True};post('payables/payments',{**pd,'amount':'10001'},422);post('payables/payments',pd);post('payables/payments',pd,422);assert get('operations')['vendor_bill'][0]['balance']==600000
    post('books/journal',{'date':now,'reference':'bypass','memo':'bypass','confirm':True,'lines':[{'account':'5200','debit':'100'},{'account':'2100','credit':'100'}]},422)
    post('books/journal',{'date':now,'reference':'capital','memo':'Test opening capital','flow':'financing','confirm':True,'lines':[{'account':'1100','debit':'100000'},{'account':'3100','credit':'100000'}]})
    # 13 week planning uses exact booked cash, not clearing; no posting from forecast.
    fdata={'as_of':now,'reserve':'50000','downside_collection_pct':'50','upside_collection_pct':'110','downside_operating_cost_pct':'110','basis':'Synthetic approved forecast assumptions','confirm':True,'weeks':[{'collections':'10000','other_in':'0','operating_out':'10000','tax_out':'0','financing_out':'0','basis':'Test weekly cash assumptions'} for _ in range(13)]}
    before=get('books?start='+start+'&end='+now);assert before['debits']==before['credits'];assert before['balance_sheet']['balanced'];assert next(x for x in before['trial_balance'] if x['account']=='2100')['closing']==-600000
    forecast=post('planning/forecasts',fdata);assert forecast['opening_cash']==10000000 and forecast['scenarios']['base']['closing']==10000000 and forecast['scenarios']['downside']['closing']==2200000 and forecast['scenarios']['downside']['reserve_gap']==2800000;assert post('planning/forecasts',fdata)['id']==forecast['id'];assert get('books?start='+start+'&end='+now)['debits']==before['debits']
    cfo=get('cfo/monthly?month='+month);assert cfo['forecast']['id']==forecast['id'] and cfo['workforce']['billable_minutes']==210 and cfo['workforce']['approved_minutes']==210 and cfo['clients'][0]['allocated_cost']==175000 and cfo['balance_sheet']['balanced'];assert cfo['clients'][0]['contribution'] is None
    snap=post('cfo/snapshot',{'month':month,'confirm':True});pdf=c.get('/api/cfo/snapshots/'+snap['id']+'.pdf');assert pdf.status_code==200 and len(PdfReader(io.BytesIO(pdf.content)).pages)>=1
    # Existing snapshots do not change when subsequent assumptions are approved.
    changed=post('planning/forecasts',{**fdata,'reserve':'60000'});assert changed['id']!=forecast['id'];assert get('cfo/snapshots/'+snap['id']+'.json')['data']['forecast']['id']==forecast['id']
    # Bank statement import is evidence-only until a matching journal is confirmed.
    bankdata={'source':'Synthetic primary statement','csv':f'date,reference,credit,debit,description\n{now},BANK-DEBIT-01,0,4000,Vendor payment','confirm':True}
    before=get('books?start='+start+'&end='+now);batch=post('banking/import',bankdata);assert batch['new_count']==1 and post('banking/import',bankdata)['id']==batch['id'];assert get('books?start='+start+'&end='+now)['cash_flow']['closing']==before['cash_flow']['closing']
    post('banking/import',{**bankdata,'csv':bankdata['csv'].replace(',4000,',',4001,')},422)
    state=get('banking');line=state['lines'][0];assert len(line['candidates'])==1
    post('banking/match',{'line_id':line['id'],'journal_id':line['candidates'][0]['id'],'confirm':True});post('banking/match',{'line_id':line['id'],'journal_id':line['candidates'][0]['id'],'confirm':True},422)
    assert get('banking')['lines'][0]['status']=='matched' and get('books?start='+start+'&end='+now)['cash_flow']['closing']==9600000
    assert any('Forecast snapshot is stale' in x for x in get('cfo/monthly?month='+month)['exceptions'])
    # TDS evidence is reviewed against confirmed book amount, not the expected rate alone.
    pay=post('payments',{'invoice_id':inv['id'],'amount':'2970','tds':'30','received_date':now,'mode':'bank','reference':'TEST-TDS-UTR'});post('payments/'+pay['id']+'/confirm',{'confirm':True,'note':'Synthetic receipt and withholding confirmation'})
    ch={'X-CSRF-Token':get('portal/state',customer)['csrf']};ah={'X-CSRF-Token':get('portal/state',another)['csrf']};proof=c.get('/api/invoices/'+inv['id']+'/pdf').content
    tax_form={'invoice_id':inv['id'],'date':now,'period':month,'kind':'tds','amount':'30','reference':'Synthetic tax evidence fixture'}
    def upload_tax(p,h,data):return p.post('/api/portal/tax-evidence',headers=h,data=data,files={'file':('test-evidence.pdf',proof,'application/pdf')})
    assert upload_tax(another,ah,tax_form).status_code==404
    assert upload_tax(customer,ch,{**tax_form,'amount':'31'}).status_code==200;te=get('portal/tax-evidence',customer)[0];post('tax/evidence/'+te['id']+'/review',{'confirm':True,'decision':'matched_evidence','note':'Wrong amount'},422);post('tax/evidence/'+te['id']+'/review',{'confirm':True,'decision':'discrepancy','note':'Synthetic mismatched source'})
    assert customer.get('/api/portal/tax-evidence/'+te['id']+'/pdf').status_code==200 and another.get('/api/portal/tax-evidence/'+te['id']+'/pdf').status_code==404 and not get('portal/tax-evidence',another)
    # Separate corrected PDF version, supplied by admin; only metadata shared.
    updated=c.post('/api/tax/evidence',headers=h,data=tax_form,files={'file':('corrected.pdf',proof+b'\n% corrected test evidence','application/pdf')});assert updated.status_code==200,updated.text;eid=updated.json()['id'];post('tax/evidence/'+eid+'/review',{'confirm':True,'decision':'matched_evidence','note':'Reviewed synthetic fixture; official status unverified'});assert customer.get('/api/portal/tax-evidence/'+eid+'/pdf').status_code==404
    txrow=next(x for x in get('cfo/monthly?month='+month)['tax_exceptions'] if x['invoice_id']==inv['id']);assert txrow['tds_evidence']=='matched_supplied_evidence' and txrow['official_match']=='not_verified';assert get('cfo/monthly?month='+month)['payable_control']['reconciled'];tcsv=customer.get('/api/portal/tax-reconciliation.csv',params={'start':start,'end':now});assert tcsv.status_code==200 and 'matched_supplied_evidence' in tcsv.text and '30.00' in tcsv.text;assert inv['ref'] not in another.get('/api/portal/tax-reconciliation.csv',params={'start':start,'end':now}).text
    payroll=post('payroll',{'employee_id':e['id'],'period':month,'earnings':'0','deductions':'0','reimbursements':'0','reason':'Synthetic reviewed salary'})
    post('payroll/'+payroll['id']+'/approve',{'confirm':True});slip=post('payroll/'+payroll['id']+'/paid',{'confirm':True,'paid_date':now,'reference':'SYNTHETIC-SALARY'})
    assert p.get('/api/people/files/'+slip['pdf_id']).status_code==200 and q.get('/api/people/files/'+slip['pdf_id']).status_code==404
    assert len(get('people/state',p)['payroll'])==1 and not get('people/state',q)['payroll']
    post('employees/'+e['id']+'/portal',{'confirm':True,'enabled':False});assert p.get('/api/people/state').status_code==401
    if os.getenv('CAPTURE_R03')=='1':
        # Browser render against real API responses. q has authorised employee session; use customer and admin as well.
        from playwright.sync_api import sync_playwright
        bridge="<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>"
        with sync_playwright() as browser_runtime:
            browser=browser_runtime.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
            def page_for(tc,path,w):
                pg=browser.new_page(viewport={'width':w,'height':900});errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
                def call(url,method,headers,body):
                    res=tc.request(method,url,headers=headers,content=body if isinstance(body,str) else None);return {'status':res.status_code,'body':res.json()}
                pg.expose_function('testApi',call);html=tc.get(path).text.replace('<head>','<head>'+bridge,1);logo=a.ROOT/'static/logo.png';import base64;html=html.replace('/brand-logo','data:image/png;base64,'+base64.b64encode(logo.read_bytes()).decode());pg.set_content(html,wait_until='domcontentloaded');return pg,errors
            pg,errs=page_for(c,'/',1440);pg.locator('.quietmetric').first.wait_for(timeout=15000);pg.wait_for_timeout(4900)
            for view,heading in [('commercial','Service catalogue'),('work','Timesheets & work reports'),('payables','Payables ledger'),('planning','Assumption versions'),('banking','Statement register'),('taxEvidence','Submitted evidence')]:
                pg.evaluate(f"go('{view}')");pg.get_by_role('heading',name=heading,exact=True).wait_for();pg.wait_for_timeout(650);pg.screenshot(path='/mnt/data/Hue_Cycle_R03_'+view+'.png',full_page=False)
                for width in [390,320,768,1440]:
                    pg.set_viewport_size({'width':width,'height':900});pg.wait_for_timeout(80);assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(view,width)
            pg.evaluate("go('cfo')");pg.get_by_role('button',name='Generate',exact=True).click();pg.get_by_role('heading',name='Workforce economics').wait_for();pg.screenshot(path='/mnt/data/Hue_Cycle_R03_cfo.png');assert not errs,errs
            employee,errs=page_for(q,'/people',390);employee.get_by_role('heading',name='Time with purpose.').wait_for();employee.screenshot(path='/mnt/data/Hue_Cycle_R03_people.png');employee.get_by_role('button',name='Timesheets').click();employee.get_by_role('heading',name='Record work').wait_for();assert not errs,errs
            custpage,errs=page_for(customer,'/portal',390);custpage.get_by_role('button',name='Work',exact=True).click();custpage.get_by_role('heading',name='Approved service plans').wait_for();custpage.screenshot(path='/mnt/data/Hue_Cycle_R03_customer_work.png');assert not errs,errs
            for page in [employee,custpage]:
                for width in [320,390,768,1440]:
                    page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(80);assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
            browser.close()
