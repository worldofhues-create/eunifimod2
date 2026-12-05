"""R14-R18 synthetic vertical proof through actual authenticated APIs."""
import os,tempfile,hashlib,re,io,copy,json,subprocess
from datetime import date,datetime,timezone
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='c'*64,ADMIN_EMAIL='batch-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test only',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-owner-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from pypdf import PdfWriter
import app as a,fpna,exchange,studio,projects
from store import tx,all_of,add,by_id

def test_commissioning_batch(monkeypatch):
    monkeypatch.setattr(a,'today',lambda:date(2026,12,6));monkeypatch.setattr(studio,'clock',lambda:datetime(2026,12,6,12,tzinfo=timezone.utc));sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    def sign(c,addr,password):
        assert c.post('/api/auth/start',json={'email':addr,'password':password}).status_code==200
        assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)}).status_code==200
        return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    c=TestClient(a.app);h=sign(c,a.ADMIN,pw)
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json={'confirm':True,**d});assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def get(path,status=200,client=c):
        r=client.get('/api/'+path);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def doc(kind,label):
        b=io.BytesIO();w=PdfWriter();w.add_blank_page(width=100,height=100);w.add_metadata({'/Title':'Synthetic only / '+label});w.write(b)
        res=c.post('/api/statutory/documents',headers=h,data={'kind':kind,'reference':label},files={'file':('synthetic.pdf',b.getvalue(),'application/pdf')});assert res.status_code==200,res.text;return res.json()
    staff=post('identity/staff',dict(name='Independent synthetic administrator',email='batch-reviewer@example.test',role='administrator'));r=TestClient(a.app);rh=sign(r,staff['staff']['email'],staff['temporary_password']);post('identity/password',dict(current_password=staff['temporary_password'],password='personal-synthetic-password'),client=r,headers=rh);rh=sign(r,staff['staff']['email'],'personal-synthetic-password')
    with tx() as db:
        contract=add(db,'contract',{'name':'Synthetic employment agreement'});e=add(db,'employee',dict(name='Synthetic worker',email='worker@example.test',start='2026-11-01',status='active',gross=100000,contract_id=contract['id'],people_enabled=True,people_version=1));project=projects.create_project(db,dict(code='P-BATCH',name='Synthetic project',status='active',start='2026-11-01',end='2026-12-31',member_ids=[e['id']]),a.ADMIN);task=projects.create_task(db,dict(project_id=project['id'],employee_id=e['id'],status='todo',start='2026-11-23',due='2026-12-01',title='Synthetic task',code='T-BATCH'),a.ADMIN)
    post('books/journal',dict(date='2026-10-31',reference='OPEN',memo='Synthetic capital',flow='financing',lines=[dict(account='1100',debit='10000'),dict(account='3100',credit='10000')]))
    ev=doc('payroll_review','Synthetic reviewed compensation');p=dict(kind='accrual',employee_id=e['id'],period='2026-11',date='2026-11-30',document_id=ev['id'],earnings='100',reimbursements='50',deductions={'epf':'100','income_tax':'50'},employer={'epf':'120'},reason='Reviewed synthetic components')
    post('advanced-payroll/reviews',{**p,'deductions':{'epf':'5000'}},422);q=post('advanced-payroll/reviews',p);post('advanced-payroll/reviews',p,422)
    def decide(q,status=200,client=r,headers=rh):return post('advanced-payroll/reviews/'+q['id']+'/decision',dict(decision='approve',note='Independent review'),status,client,headers)
    decide(q,403,c,h);v=decide(q);decide(q,422);pid=v['payroll_id']
    d=get('cfo/monthly?month=2026-11');tb={x['account']:x['closing'] for x in d['trial_balance']};assert tb['2400']==-100000 and tb['2421']==-5000 and tb['2422']==-22000 and tb['5120']==12000 and d['balance_sheet']['balanced']
    assert d['structured_payroll']['gross']==110000 and d['structured_payroll']['net']==100000
    post('payroll/'+pid+'/paid',dict(paid_date='2026-12-02',reference='SAL-1'),422)
    post('banking/import',dict(source='Synthetic statement',csv='date,reference,credit,debit,description\n2026-12-02,SAL-1,0,1000,Salary\n2026-12-03,DEP-1,0,200,Deposit\n'))
    ls=get('advanced-payroll')['lines'];line=lambda ref:next(x['id'] for x in ls if x['reference']==ref)
    paid=post('payroll/'+pid+'/paid',dict(paid_date='2026-12-02',reference='SAL-1',bank_line_id=line('SAL-1')));assert paid['status']=='paid' and paid['pdf_id'];post('payroll/'+pid+'/paid',dict(paid_date='2026-12-02',reference='SAL-1',bank_line_id=line('SAL-1')),422)
    dep=doc('payroll_deposit','Synthetic deposit');p=dict(kind='deposit',category='epf',date='2026-12-03',amount='200',line_id=line('DEP-1'),document_id=dep['id'],reason='Verified principal deposit');post('advanced-payroll/reviews',{**p,'amount':'201'},422);decide(post('advanced-payroll/reviews',p));post('advanced-payroll/reviews',p,422)
    d=get('cfo/monthly?month=2026-12');assert d['structured_payroll']['controls']['epf']['register']==2000 and d['structured_payroll']['controls']['income_tax']['register']==5000 and d['cash_flow']['closing']==880000
    assert get('cfo/monthly?month=2026-11')['structured_payroll']['controls']['epf']['register']==22000
    # Budget version and coherent forecast. Nothing is posted by the scenario.
    b=post('fpna/budgets',dict(month='2026-11',revenue='1000',expense='1500',reason='Synthetic first budget'));b2=post('fpna/budgets',dict(month='2026-11',revenue='2000',expense='1500',reason='Reviewed revision'));assert b2['supersedes']==b['id']
    f=post('fpna/forecasts',dict(base_month='2026-11',reserve='1000',reason='Illustrative forecast',months=[dict(revenue='2000',payroll='1000',operating_cost='500',capex='100',depreciation='10',loan_draw='0',loan_repay='0',collection_rate='50',supplier_payment_rate='50')]*3));assert all(x['balance_sheet']['balanced'] for s in f['scenarios'].values() for x in s);base=f['scenarios']['base'][0];assert base['pnl']['profit']==49000 and base['cash_flow']['closing']==965000
    z=get('fpna?month=2026-11');assert z['budget_id']==b2['id'] and not z['forecast']['stale'];assert post('fpna/forecasts',dict(base_month='2026-11',reserve='1000',reason='Invalid scenario',months=[dict(depreciation='1000000',collection_rate='50',supplier_payment_rate='50')]),422)
    # A later backdated valid journal changes the source and stale state, not saved assumptions.
    post('books/journal',dict(date='2026-11-30',reference='REV-CAP',memo='Additional capital',flow='financing',lines=[dict(account='1100',debit='100'),dict(account='3100',credit='100')]));assert get('fpna?month=2026-11')['forecast']['stale']
    snap=post('cfo/snapshot',dict(month='2026-11'));pdf=c.get('/api/cfo/snapshots/'+snap['id']+'.pdf');assert pdf.status_code==200 and pdf.content.startswith(b'%PDF');from pypdf import PdfReader
    text=' '.join(x.extract_text() or '' for x in PdfReader(io.BytesIO(pdf.content)).pages);assert 'Reviewed payroll components' in text and 'Contribution after approved time cost' in text and 'STALE' in text
    # Rule-to-case automation: no financial changes, duplicate-safe, revalidation.
    post('studio/rules/task_overdue',dict(expected_version=0,enabled=True,email_enabled=False,threshold=1,run_minute=0,reason='Synthetic policy'))
    p=post('hues/policy',dict(expected_version=0,enabled=True,rules=['task_overdue'],reason='Internal action register only'));assert post('hues/run',{})['created']==1 and post('hues/run',{})['created']==0
    case=get('hues')['cases'][0];assert case['finding']['target']==task['id'];post('hues/cases/'+case['id']+'/decision',dict(decision='assign',owner='unknown@example.test',due='2026-12-07',note='Reject unknown owner'),422)
    post('hues/cases/'+case['id']+'/decision',dict(decision='assign',owner=a.ADMIN,due='2026-12-07',note='Review task status'))
    with tx() as db:projects.task_update(db,task['id'],dict(status='done',note='Synthetic completion'),a.ADMIN)
    assert post('hues/run',{})['reassessment']==1
    assert get('hues')['cases'][0]['status']=='needs_reassessment'
    # Neutral entity export and bounded gross aggregation with strict duplicate and checksum controls.
    export=get('exchange/statement?month=2026-11');assert 'worker@example.test' not in str(export);other=copy.deepcopy(export);other['content']['entity_id']='secondary';other['content']['instance_id']='test-secondary';other['sha256']=fpna.sha(other['content']);group=post('exchange/aggregate',dict(bundles=[export,other]));assert group['balance_sheet']['balanced'] and group['cash_flow']['closing']==2*export['content']['cash_flow']['closing'];post('exchange/aggregate',dict(bundles=[export,export]),422);other['content']['currency']='USD';post('exchange/aggregate',dict(bundles=[export,other]),422);other['sha256']=fpna.sha(other['content']);post('exchange/aggregate',dict(bundles=[export,other]),422)
    for path in ['advanced-payroll','fpna?month=2026-11','hues','exchange/statement?month=2026-11']:assert TestClient(a.app).get('/api/'+path).status_code==401

    js="""import {readStatement} from './integrations/eunifi/statement.mjs';import fs from 'node:fs';const b=JSON.parse(fs.readFileSync(0,'utf8'));const d=readStatement(b,{organisationId:b.content.organisation_id,entityId:b.content.entity_id});if(d.status!=='provisional_unverified_origin'||typeof d.cashFlow.closing!=='string')process.exit(1);try{readStatement(b,{organisationId:'foreign',entityId:b.content.entity_id});process.exit(2)}catch{};b.content.cash_flow.closing++;try{readStatement(b,{organisationId:b.content.organisation_id,entityId:b.content.entity_id});process.exit(3)}catch{};console.log('Node consumer / checksum / entity scope: PASS');"""
    res=subprocess.run(['node','--input-type=module','-e',js],input=json.dumps(export),text=True,capture_output=True,timeout=10);assert res.returncode==0,res.stderr
    state=get('commissioning');assert state['production_mode_blocked'] and not state['production_qualified'];assert 'SESSION_KEY' not in str(state) and 'c'*64 not in str(state)

def test_preflight_and_stale_reminder(monkeypatch):
    import commissioning
    x=commissioning.status({'SESSION_KEY':'f'*64,'COOKIE_SECURE':'1','APP_ENV':'production','PUBLIC_ORIGIN':'https://example.test','MS_CLIENT_SECRET':'private-test-secret'})
    assert x['gates']['secure_session_configured'] and not x['production_qualified'] and 'private-test-secret' not in json.dumps(x) and 'f'*64 not in json.dumps(x)
    monkeypatch.setattr(a,'today',lambda:date(2026,12,6))
    invoice=dict(id='test',client_id='test-cl',status='issued',expected_balance=10000,due_date='2026-12-06',deferred=False);customer=dict(email='fixture@example.test')
    monkeypatch.setattr(a,'by_id',lambda c,k,id:invoice if k=='invoice' else customer if k=='client' else None)
    row=dict(ref='reminder:test:0',to=customer['email'],created_date='2026-12-06',body='Expected outstanding payment: '+a.fmt(10000)+'. Due 2026-12-06.')
    assert a.allow_collection_reminder(None,row)
    assert not a.allow_collection_reminder(None,{**row,'created_date':'2026-12-05'})
    invoice['expected_balance']=5000;assert not a.allow_collection_reminder(None,row)
    invoice['expected_balance']=0;assert not a.allow_collection_reminder(None,row)
