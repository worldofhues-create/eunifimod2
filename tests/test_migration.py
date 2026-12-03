"""R06 synthetic day-one migration, projects, attendance and isolation."""
import os,tempfile,hashlib,re,io,json
from datetime import date, datetime, timezone
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='a'*64;os.environ['ADMIN_EMAIL']='migration@example.test';pw='migration-fixture-password';salt=b'5'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ.update(ISSUER_NAME='Hue Cycle / TEST',ISSUER_ADDRESS='Synthetic',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='TEST')
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfWriter
from openpyxl import load_workbook
from store import tx,all_of,by_ref
import app as a
import migration

def test_migration_and_project_delivery(monkeypatch):
    out=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:out.append(args));monkeypatch.setattr(a,'today',lambda:date(2026,11,30));monkeypatch.setattr(a.operations,'stamp',lambda:datetime(2026,11,30,5,0,tzinfo=timezone.utc).isoformat());c=TestClient(a.app)
    def otp():return re.search(r'\b(\d{6})\b',out[-1][2]).group(1)
    def get(path,client=c,expected=200):
        r=client.get('/api/'+path);assert r.status_code==expected,(path,r.status_code,r.text[:300]);return r.json()
    assert c.get('/api/migration').status_code==401 and c.get('/api/projects').status_code==401
    assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200;h={'X-CSRF-Token':get('session')['csrf']}
    def post(path,d,expected=200,client=c,headers=h):
        r=client.post('/api/'+path,json=d,headers=headers);assert r.status_code==expected,(path,r.status_code,r.text[:1500]);return r.json()
    def doc_upload(alias,raw,purpose='evidence',name=None):
        r=c.post('/api/migration/evidence',headers=h,data={'reference':alias,'purpose':purpose},files={'file':(name or alias+'.pdf',raw,'application/pdf')});assert r.status_code==200,(alias,r.text);return r.json()
    def pdf(alias):
        w=PdfWriter();w.add_blank_page(width=200,height=200);w.add_metadata({'/Title':'Synthetic original evidence '+alias});b=io.BytesIO();w.write(b);return b.getvalue()
    q={'party':'Synthetic signed client commercial agreement','fee':'Approved monthly fee INR 340000','duration':'October through December synthetic agreement term','billing':'Monthly retainer billing on the twentieth','salary':'Approved employee monthly gross salary INR 50000'}
    doc=Document();[doc.add_paragraph(x) for x in q.values()];b=io.BytesIO();doc.save(b);doc_upload('signed',b.getvalue(),'contract','contract.docx')
    def ev(*keys):return json.dumps({k:{'page':1,'quote':q[k]} for k in keys})
    aliases=['opening','invoice_original','bank_proof','receipt_original','recognition','attendance','timesheets','vendor_bill','vendor_payment','expense','payroll','payslip','bank_statement','journal','tax']
    evidence={alias:doc_upload(alias,pdf(alias)) for alias in aliases}
    # Empty ledger before staging, and original sources private.
    assert not get('state')['client'] and not get('state')['invoice']
    def data():
        return {
          'clients':[dict(external_id='C1',name='Client A',email='client@example.test',contract_ref='signed',evidence_json=ev('party','fee','duration','billing'),base='340000',gst_rate='0',tds_rate='1',tax_basis='Synthetic verified historical terms; not official tax status',start='2026-10-01',end='2026-12-31',frequency='recurring',months='2026-10;2026-11;2026-12',billing_day='20',due_days='15',description='Retainer'),dict(external_id='C2',name='Other client',email='other@example.test',contract_ref='signed',evidence_json=ev('party','fee','duration','billing'),base='1000',gst_rate='0',tds_rate='0',tax_basis='Synthetic fixture',start='2026-10-01',end='2026-12-31',frequency='once',billing_day='20',due_days='15',description='Other retainer')],
          'employees':[dict(external_id='E1',name='Employee A',email='employee@example.test',contract_ref='signed',evidence_json=ev('party','salary','duration'),gross='50000',start='2026-10-01'),dict(external_id='E2',name='Employee B',email='other-employee@example.test',contract_ref='signed',evidence_json=ev('party','salary','duration'),gross='50000',start='2026-10-01')],
          'vendors':[dict(external_id='V1',name='Vendor A',email='vendor@example.test',legal_reference='Synthetic vendor authority')],
          'projects':[dict(external_id='P1',code='PROJECT1',name='Brand build',client_key='C1',start='2026-10-01',end='2026-12-31',status='active',member_keys='E1',description='Identity delivery'),dict(external_id='P2',code='PROJECT2',name='Other project',client_key='C2',start='2026-10-01',end='2026-12-31',status='active',member_keys='E2',description='Confidential project')],
          'tasks':[dict(external_id='T2',project_key='P1',parent_key='T1',code='SUB',title='Identity exploration',employee_key='E1',start='2026-10-01',due='2026-12-20',priority='high',status='done',estimate_minutes='120',description='Historical finished work'),dict(external_id='T1',project_key='P1',code='TOP',title='Brand identity',employee_key='E1',start='2026-10-01',due='2026-12-31',priority='high',status='in_progress',estimate_minutes='240',description='Ongoing design'),dict(external_id='T3',project_key='P2',code='TOP',title='Other confidential task',employee_key='E2',start='2026-10-01',due='2026-12-31',status='todo')],
          'cost_rates':[dict(external_id='RATE1',employee_key='E1',month='2026-10',hourly_cost='500',capacity_minutes='9600',basis='Reviewed synthetic monthly rate')],
          'attendance':[dict(external_id='ATT1',employee_key='E1',start_at='2026-10-21T09:00:00+05:30',end_at='2026-10-21T17:00:00+05:30',source_ref='attendance',note='Verified original register')],
          'timesheets':[dict(external_id='TIME1',employee_key='E1',task_key='T2',date='2026-10-21',start_min='540',end_min='660',break_minutes='30',report='Historical identity research',review_status='approved',historical_billable_minutes='90',source_ref='timesheets')],
          'opening_balances':[dict(external_id='OPEN1',date='2026-09-30',source_ref='opening',lines_json=json.dumps([{'account':'1100','debit':'100000','credit':'0'},{'account':'3100','debit':'0','credit':'100000'}]))],
          'invoices':[dict(external_id='I1',client_key='C1',invoice_ref='HCL/INV/2627/0040',period='2026-10',issue_date='2026-10-20',due_date='2026-11-04',description='Original invoice',base='340000',gst='0',expected_tds='3400',source_ref='invoice_original')],
          'payments':[dict(external_id='PAY1',invoice_key='I1',reference='ORIGINAL-UTR',received_date='2026-10-24',mode='bank',amount='330000',tds='3400',source_ref='bank_proof',receipt_ref='ORIGINAL-REC',receipt_source_ref='receipt_original')],
          'recognition':[dict(external_id='RECOG1',invoice_key='I1',date='2026-10-31',amount='340000',source_ref='recognition',note='Synthetic completed contracted service')],
          'vendor_bills':[dict(external_id='B1',vendor_key='V1',reference='V-001',date='2026-10-21',due_date='2026-10-30',amount='10000',description='Synthetic verified no GST/TDS bill',source_ref='vendor_bill')],
          'vendor_payments':[dict(external_id='VP1',bill_key='B1',reference='V-UTR',date='2026-10-25',amount='4000',source_ref='vendor_payment')],
          'expenses':[dict(external_id='EXP1',vendor='Software',date='2026-10-25',amount='1000',description='Synthetic historical expense',reference='EXP-UTR',source_ref='expense')],
          'payroll':[dict(external_id='SAL1',employee_key='E1',period='2026-10',accounting_date='2026-10-31',gross='50000',earnings='1000',deductions='2000',reimbursements='500',status='paid',paid_date='2026-11-01',payment_reference='SAL-UTR',payslip_ref='ORIGINAL-PAYSLIP',source_ref='payroll',payslip_source_ref='payslip')],
          'bank_transactions':[dict(external_id='BANK1',date='2026-10-24',reference='BANK-CREDIT-1',credit='330000',debit='0',description='Original customer receipt',source_ref='bank_statement')],
          'journal_entries':[dict(external_id='J1',date='2026-10-10',reference='LOAN-1',memo='Synthetic verified capital loan',flow='financing',lines_json=json.dumps([{'account':'1100','debit':'10000','credit':'0'},{'account':'2500','credit':'10000','debit':'0'}]),source_ref='journal')],
          'tax_evidence':[dict(external_id='TAX1',invoice_key='I1',kind='tds',date='2026-10-24',period='2026-10',amount='3400',reference='Historical TDS source, not verified',source_ref='tax')]
        }
    def workbook(rows):
        wb=load_workbook(io.BytesIO(migration.template_bytes()));
        for kind,rs in rows.items():
            for item in rs:wb[kind].append([item.get(k,'') for k in migration.SCHEMA[kind]])
        buf=io.BytesIO();wb.save(buf);return buf.getvalue()
    def stage(rows):
        r=c.post('/api/migration/stage',headers=h,data={'source':'Synthetic day-one data'},files={'file':('intake.xlsx',workbook(rows),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')});assert r.status_code==200,r.text;return r.json()
    # One bad row causes full rejection, without persisting anything in books or master data.
    bad=data();bad['payments'][0]['amount']='999999';preview=stage(bad);assert preview['status']=='exceptions',preview;assert any(x['dataset']=='payments' for x in preview['review']['errors']);assert not get('state')['client'] and not get('projects')['projects'];post('migration/'+preview['id']+'/commit',{'confirm':True,'sha':preview['ref'],'note':'Not permitted'},422)
    good=data();preview=stage(good);assert preview['status']=='ready',preview;assert preview['review']['controls']['balanced'];assert preview['review']['controls']['receivables']==660000;assert preview['review']['controls']['payables']==600000;assert not get('state')['invoice'];assert not get('state')['outbox'];assert get('books?start=2026-10-01&end=2026-11-30')['balance_sheet']['assets']==0
    committed=post('migration/'+preview['id']+'/commit',{'confirm':True,'sha':preview['ref'],'note':'Synthetic fully reviewed sources and opening balance'});assert committed['status']=='committed';assert stage(good)['id']==committed['id'];assert post('migration/'+preview['id']+'/commit',{'confirm':True,'sha':preview['ref'],'note':'Idempotent replay'})['id']==committed['id']
    db=get('state');assert len(db['client'])==2 and len(db['employee'])==2 and len(db['invoice'])==1 and len(db['payment'])==1 and not db['outbox'];cl,other=db['client'];emp,other_emp=db['employee'];inv=db['invoice'][0];assert inv['ref']=='HCL/INV/2627/0040' and inv['balance']==660000 and inv['historical_import'] and db['payment'][0]['receipt_ref']=='ORIGINAL-REC';assert c.get('/api/invoices/'+inv['id']+'/pdf').content==c.get('/api/migration/evidence/'+evidence['invoice_original']['id']+'/file').content
    assert get('operations')['attendance'][0]['source']=='historical_import' and get('operations')['attendance'][0]['elapsed_seconds']==28800;assert get('operations')['timesheet'][0]['historical_import'];assert get('operations')['timesheet'][0]['allocated_cost']==75000
    assert get('books?start=2026-10-01&end=2026-11-30')['balance_sheet']['balanced'];assert get('books?start=2026-10-01&end=2026-11-30')['cash_flow']['opening']==10000000;assert get('books?start=2026-10-01&end=2026-11-30')['cash_flow']['closing']==11000000;assert a.run_schedule()==0
    # Missing November invoice blocks activation of imported recurring agreement.
    post('migration/clients/'+cl['id']+'/release-hold',{'confirm':True,'note':'Review incomplete'},422)
    post('books/journal',{'date':'2026-09-30','reference':'Too early','memo':'Overlaps opening','flow':'financing','confirm':True,'lines':[{'account':'1100','debit':'100'},{'account':'3100','credit':'100'}]},422)
    # Changed external record rejected; existing exact data skipped in a different batch.
    changed={'projects':[dict(good['projects'][0],name='Changed project')]};assert stage(changed)['status']=='exceptions'
    exact={'projects':[good['projects'][0]]};dup=stage(exact);assert dup['status']=='ready' and dup['review']['counts']['projects']['skipped']==1
    ps=get('projects');p1=next(x for x in ps['projects'] if x['code']=='PROJECT1');p2=next(x for x in ps['projects'] if x['code']=='PROJECT2');parent=next(x for x in ps['tasks'] if x['title']=='Brand identity');sub=next(x for x in ps['tasks'] if x['title']=='Identity exploration');foreign=next(x for x in ps['tasks'] if x['title']=='Other confidential task');assert sub['parent_id']==parent['id'] and sub['approved_minutes']==90
    new=post('projects/tasks',dict(project_id=p1['id'],parent_id=parent['id'],code='SUB2',title='Review artwork',employee_id=emp['id'],start='2026-11-01',due='2026-12-20',priority='high',estimate_minutes='90',confirm=True));post('projects/tasks',{**new,'code':'NEST','parent_id':new['id'],'confirm':True},422);post('projects/tasks',{**new,'code':'WRONG','project_id':p2['id'],'confirm':True},422)
    post('projects/tasks/'+parent['id']+'/status',{'confirm':True,'status':'done','note':'Cannot complete before subtasks'},422)
    edited=post('projects/tasks/'+new['id']+'/edit',{'title':'Review artwork v2','description':'Updated review','start':'2026-11-01','due':'2026-12-25','priority':'urgent','estimate_minutes':'120','note':'Reviewed change','confirm':True});assert edited['priority']=='urgent';post('projects/'+p1['id']+'/edit',{'name':'Brand build','description':'Updated scope','start':'2026-10-01','end':'2026-11-15','note':'Invalid narrowed dates','confirm':True},422)
    # CSV previews use same validators and do not duplicate existing references.
    raw='external_id,existing_id,email\nLINKED-E,'+emp['id']+',employee@example.test\n';res=c.post('/api/migration/stage',headers=h,data={'dataset':'employees'},files={'file':('employees.csv',raw.encode(),'text/csv')});assert res.status_code==200 and res.json()['status']=='ready' and res.json()['review']['counts']['employees']['linked']==1;assert len(get('state')['employee'])==2
    # Explicit mapping from a legacy export whose headers do not match canonical fields.
    legacy=('Record,Account key,Email address\nLEGACY-E,'+emp['id']+',employee@example.test\n').encode()
    files={'file':('legacy.csv',legacy,'text/csv')};inspect=c.post('/api/migration/inspect',headers=h,data={'header_row':'1'},files=files);assert inspect.status_code==200 and inspect.json()['headers']==['Record','Account key','Email address']
    mapping=json.dumps({'external_id':{'column':'Record'},'existing_id':{'column':'Account key'},'email':{'column':'Email address'}});mapped=c.post('/api/migration/stage',headers=h,data={'dataset':'employees','header_row':'1','mapping':mapping},files=files);assert mapped.status_code==200 and mapped.json()['status']=='ready' and mapped.json()['review']['counts']['employees']['linked']==1
    for e in [emp,other_emp]:post('employees/'+e['id']+'/portal',{'enabled':True,'confirm':True})
    def sign_employee(e):
        p=TestClient(a.app);post('people/start',{'email':e['email']},client=p,headers={});post('people/verify',{'code':otp()},client=p,headers={});return p,{'X-CSRF-Token':get('people/state',p)['csrf']}
    p,ph=sign_employee(emp);q,qh=sign_employee(other_emp);assert len(get('people/projects',p)['tasks'])==3 and len(get('people/projects',q)['tasks'])==1
    assert c.get('/api/migration/template.xlsx').status_code==200 and p.get('/api/migration/template.xlsx').status_code==401
    post('people/tasks/'+foreign['id']+'/status',{'confirm':True,'status':'review','note':'Wrong employee'},404,p,ph)
    post('people/tasks/'+new['id']+'/status',{'confirm':True,'status':'done','note':'Employee cannot approve'},422,p,ph)
    post('people/tasks/'+new['id']+'/status',{'confirm':True,'status':'review','note':'Submitted artwork'},client=p,headers=ph)
    t=post('people/timesheets',{'task_id':new['id'],'date':'2026-11-30','start_min':540,'end_min':630,'break_minutes':0,'report':'Review artwork'},client=p,headers=ph);post('people/timesheets',{'task_id':foreign['id'],'date':'2026-11-30','start_min':700,'end_min':760,'break_minutes':0,'report':'Wrong task'},404,p,ph)
    post('work/timesheets/'+t['id']+'/review',{'confirm':True,'decision':'approved','billable_minutes':'0','note':'Reviewed task work'});post('projects/tasks/'+new['id']+'/status',{'confirm':True,'status':'done','note':'Approved deliverable'});post('projects/tasks/'+parent['id']+'/status',{'confirm':True,'status':'done','note':'Approved complete'});post('projects/'+p1['id']+'/status',{'confirm':True,'status':'completed','note':'All work complete'});assert next(x for x in get('projects')['projects'] if x['id']==p1['id'])['progress_pct']==100
    sess=post('people/check-in',{'confirm':True},client=p,headers=ph);post('people/check-in',{'confirm':True},422,p,ph);post('people/check-out',{'confirm':True,'id':sess['id']},404,q,qh);post('people/check-out',{'confirm':True,'id':sess['id']},client=p,headers=ph);reg=get('work/attendance-register?start=2026-10-01&end=2026-11-30&employee_id='+emp['id']);assert len(reg['rows'])==2 and all(x['employee_id']==emp['id'] for x in reg['rows']);assert reg['rows'][0]['start_local'].endswith('+05:30');assert c.get('/api/work/attendance-register.csv?start=2026-10-01&end=2026-11-30&employee_id='+emp['id']).status_code==200;assert get('people/state',q)['attendance']==[]
    for customer in [cl,other]:post('clients/'+customer['id']+'/portal',{'confirm':True,'enabled':True,'share_contract':False})
    def customer_sign(client):
        p=TestClient(a.app);post('portal/start',{'email':client['email']},client=p,headers={});post('portal/verify',{'code':otp()},client=p,headers={});return p
    cust,another=customer_sign(cl),customer_sign(other);assert not get('portal/projects',cust)['projects'];post('projects/'+p1['id']+'/share',{'confirm':True,'enabled':True});public=get('portal/projects',cust);assert len(public['projects'])==1 and 'member_ids' not in public['projects'][0] and not get('portal/projects',another)['projects'];assert get('portal/state',cust)['ledger_reconciled'] and get('portal/state',cust)['totals']['balance']==660000;assert not get('portal/state',another)['invoices'];assert cust.get('/api/migration/evidence/'+evidence['bank_proof']['id']+'/file').status_code==401
    # Original issued invoice numbers inform the next actual sequence; no reissue on migration.
    with tx() as conn:assert a.next_ref(conn,'invoice','INV')=='HCL/INV/2627/0041'
    # Bank import is evidence-only until reviewed matching.
    bank=get('banking');l=bank['lines'][0];assert l['status']=='unmatched' and len(l['candidates'])==1;post('banking/match',{'confirm':True,'line_id':l['id'],'journal_id':l['candidates'][0]['id']});assert get('books?start=2026-10-01&end=2026-11-30')['cash_flow']['closing']==44000000
    if os.getenv('CAPTURE_R06')=='1':
        from playwright.sync_api import sync_playwright
        from pathlib import Path
        import base64
        bridge="<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>"
        with sync_playwright() as pl:
            browser=pl.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
            def page_for(tc,path,w):
                pg=browser.new_page(viewport={'width':w,'height':900});errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
                def call(url,method,headers,body):
                    res=tc.request(method,url,headers=headers,content=body if isinstance(body,str) else None);return {'status':res.status_code,'body':res.json()}
                pg.expose_function('testApi',call);html=tc.get(path).text.replace('<head>','<head>'+bridge,1).replace('/brand-logo','data:image/png;base64,'+base64.b64encode((a.ROOT/'static/logo.png').read_bytes()).decode());pg.set_content(html,wait_until='domcontentloaded');return pg,errs
            pg,errs=page_for(c,'/',1440);pg.locator('.quietmetric').first.wait_for(timeout=20000);pg.wait_for_timeout(4900)
            for view,heading,name in [('projects','Project register','Projects'),('migration','Migration register','Migration'),('attendanceRegister','Attendance register','Attendance')]:
                pg.evaluate(f"go('{view}')");pg.get_by_role('heading',name=heading,exact=True).wait_for();pg.wait_for_timeout(200)
                if view=='attendanceRegister':pg.get_by_role('button',name='Load register').click();pg.wait_for_timeout(400)
                pg.screenshot(path='/mnt/data/Hue_Cycle_R06_'+name+'.png')
                if view=='projects':
                    pg.get_by_role('heading',name='Tasks & subtasks',exact=True).scroll_into_view_if_needed();pg.wait_for_timeout(200);pg.screenshot(path='/mnt/data/Hue_Cycle_R06_Tasks.png')
                for width in (320,390,768,1440):pg.set_viewport_size({'width':width,'height':900});pg.wait_for_timeout(100);assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(view,width)
            pg.evaluate("go('migration')");pg.get_by_role('button',name='Review',exact=True).last.click();pg.get_by_role('heading',name='Migration review').wait_for();pg.wait_for_timeout(200);pg.screenshot(path='/mnt/data/Hue_Cycle_R06_Review.png');assert not errs,errs
            employee,errs=page_for(p,'/people',390);employee.get_by_role('heading',name='Time with purpose.').wait_for();employee.get_by_role('button',name='Projects').click();employee.get_by_role('heading',name='My tasks & subtasks').wait_for();employee.screenshot(path='/mnt/data/Hue_Cycle_R06_Employee.png',full_page=True)
            for width in (320,390,768,1440):employee.set_viewport_size({'width':width,'height':900});employee.wait_for_timeout(100);assert employee.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),width
            assert not errs,errs
            browser.close()
