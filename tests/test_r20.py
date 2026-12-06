"""End-to-end synthetic qualification of reviewed profitability, conditional
workflow execution, form rules and a privacy-minimised companion credential."""
import os,tempfile,hashlib,re,io,json
from datetime import date,datetime,timezone
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='e'*64,ADMIN_EMAIL='r20-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test fixture',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F',TZ_NAME='Asia/Kolkata')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-r20-owner-password';salt=b'X'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from docx import Document
import app as a,books,studio,workforce,operations,profitability,workflows
from store import tx,all_of,by_id


def test_profit_workflow_and_companion(monkeypatch):
    current=datetime(2026,12,6,6,tzinfo=timezone.utc)
    monkeypatch.setattr(a,'today',lambda:date(2026,12,6));monkeypatch.setattr(studio,'clock',lambda:current);monkeypatch.setattr(workforce,'clock',lambda:current);monkeypatch.setattr(operations,'stamp',lambda:current.isoformat())
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    c=TestClient(a.app)
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    def sign(client,addr,p):
        r=client.post('/api/auth/start',json={'email':addr,'password':p});assert r.status_code==200,r.text
        assert client.post('/api/auth/verify',json={'code':otp()}).status_code==200
        return {'X-CSRF-Token':client.get('/api/session').json()['csrf']}
    h=sign(c,a.ADMIN,pw)
    def post(path,d,expected=200,client=c,headers=h):
        r=client.post('/api/'+path,json={**d,'confirm':True},headers=headers);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
    # An actual named independent approver; no direct test session injection.
    member=post('identity/staff',dict(name='Synthetic administrator',email='r20-review@example.test',role='administrator'))
    reviewer=TestClient(a.app);rh=sign(reviewer,member['staff']['email'],member['temporary_password'])
    post('identity/password',dict(current_password=member['temporary_password'],password='r20-independent-password'),client=reviewer,headers=rh)
    rh=sign(reviewer,member['staff']['email'],'r20-independent-password')
    # Real source upload/onboarding and conditional requirements, including migration path.
    quotes=dict(party='Signed synthetic commercial agreement',fee='Approved professional fee INR 1000',duration='Synthetic service term November through December',billing='Approved billing at agreed service delivery',salary='Approved gross salary INR 10000')
    doc=Document()
    for q in quotes.values():doc.add_paragraph(q)
    b=io.BytesIO();doc.save(b)
    cr=c.post('/api/contracts',headers=h,files={'file':('synthetic.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert cr.status_code==200;contract=cr.json()['id']
    ev=lambda *keys:{k:{'page':1,'quote':quotes[k]} for k in keys}
    cd=dict(contract_id=contract,name='Synthetic client A',email='r20-a@example.test',base='1000',gst_rate='0',tds_rate='0',tax_basis='Synthetic no-tax case',start='2026-11-01',end='2026-12-31',frequency='once',months=[],billing_day=1,due_days=10,description='Synthetic services',approved=True,evidence=ev('party','fee','duration','billing'))
    cl=post('clients',cd);cl2=post('clients',{**cd,'name':'Synthetic client B','email':'r20-b@example.test'})
    ed=dict(contract_id=contract,name='Synthetic employee',email='r20-worker@example.test',gross='10000',start='2026-11-01',approved=True,evidence=ev('party','salary','duration'))
    emp=post('employees',ed);emp2=post('employees',{**ed,'email':'r20-other@example.test','name':'Other employee'})
    post('studio/fields',dict(form='project',required_fields=[],expected_version=0,reason='Active project requires a scope',conditional_requirements=[dict(field='status',op='equals',value='active',require=['description'])]))
    pd=dict(code='R20-P',name='Project A',client_id=cl['id'],member_ids=[emp['id']],start='2026-11-01',end='2026-12-31',status='active')
    post('projects',pd,422);project=post('projects',{**pd,'description':'Reviewed scope A'})
    post('projects/'+project['id']+'/edit',dict(name='Project A',start='2026-11-01',end='2026-12-31',status='planned',description='',note='Cannot override active condition'),422)
    other=post('projects',{**pd,'code':'R20-P2','name':'Project B','client_id':cl2['id'],'description':'Reviewed scope B'})
    planned=post('projects',{**pd,'code':'R20-P3','status':'planned'})
    post('projects/'+planned['id']+'/status',dict(status='active',note='Missing required scope'),422)
    raw=b'external_id,code,name,start,end,status\nR20-I,R20-I,Missing scope,2026-11-01,2026-12-31,active\n'
    r=c.post('/api/migration/stage',headers=h,data={'dataset':'projects'},files={'file':('projects.csv',raw,'text/csv')});assert r.status_code==200 and r.json()['status']=='exceptions' and 'Scope description' in str(r.json()['review']['errors'])
    post('studio/fields',dict(form='task',required_fields=[],expected_version=0,reason='Urgent work requires estimate',conditional_requirements=[dict(field='priority',op='equals',value='urgent',require=['estimate_minutes'])]))
    t=dict(project_id=project['id'],code='T1',title='Overdue urgent deliverable',employee_id=emp['id'],start='2026-11-01',due='2026-12-02',priority='urgent')
    post('projects/tasks',t,422);task=post('projects/tasks',{**t,'estimate_minutes':120});post('projects/tasks',{**t,'code':'T2','title':'Normal deliverable','priority':'normal'})
    # Two actual balanced sealed P&L journals with source-attributed revenue and expense credit.
    with tx() as db:
        books.post(db,'synthetic_source','R20-REV','2026-11-15',[books.line('1100',100000),books.line('4100',credit=100000,party=cl['id'])],a.ADMIN,'Synthetic revenue')
        books.post(db,'synthetic_source','R20-COST','2026-11-16',[books.line('5200',60000),books.line('1100',credit=60000)],a.ADMIN,'Synthetic cost')
        books.post(db,'synthetic_source','R20-CREDIT','2026-11-17',[books.line('1100',10000),books.line('5200',credit=10000)],a.ADMIN,'Synthetic expense credit')
    ps=get('profitability?month=2026-11');assert len(ps['basis']['lines'])==3 and ps['report']['status']=='unallocated'
    def part(cid,amt,pid=None):return dict(client_id=cid,amount=amt,project_id=pid)
    keys={x['journal_ref']:x['key'] for x in ps['basis']['lines']}
    allocations=[dict(key=keys['R20-REV'],parts=[part(cl['id'],'1000',project['id'])]),dict(key=keys['R20-COST'],parts=[part(cl['id'],'400',project['id']),part('corporate','200')]),dict(key=keys['R20-CREDIT'],parts=[part('corporate','100')])]
    prop=dict(month='2026-11',ledger_sha=ps['basis']['ledger_sha'],allocations=allocations,reason='Reviewed direct costs and corporate remainder')
    post('profitability/proposals',{**prop,'allocations':allocations[:1]},422)
    bad=[{**allocations[0],'parts':[part(cl2['id'],'1000',other['id'])]},*allocations[1:]];post('profitability/proposals',{**prop,'allocations':bad},422)
    bad=[allocations[0],{**allocations[1],'parts':[part(cl['id'],'600',other['id'])]},allocations[2]];post('profitability/proposals',{**prop,'allocations':bad},422)
    p=post('profitability/proposals',prop);assert p['summary']['totals']==dict(income=100000,expense=50000,profit=50000)
    post('profitability/proposals/'+p['id']+'/decision',dict(decision='approve',note='Self approval'),403)
    post('profitability/proposals/'+p['id']+'/decision',dict(decision='approve',note='Independently reviewed full allocation'),client=reviewer,headers=rh)
    cf=get('cfo/monthly?month=2026-11');assert cf['pnl']['profit']==50000 and cf['profitability']['totals']['profit']==50000 and cf['profitability']['status']=='reviewed'
    assert next(x['contribution'] for x in cf['clients'] if x['client_id']==cl['id'])==60000
    assert sum(x['profit'] for x in cf['profitability']['rows'] if x['client_id']=='corporate')==-10000
    # Frozen Board snapshot includes the exact approved allocation.
    pack=post('cfo/board-packs',dict(month='2026-11'));snapshot=get('cfo/board-packs/'+pack['id']+'.json')['snapshot'];assert snapshot['source_manifest']['allocation_id']==p['id'] and snapshot['current']['profitability']['status']=='reviewed'
    with tx() as db:books.post(db,'synthetic_source','R20-LATER','2026-11-20',[books.line('1100',1000),books.line('4200',credit=1000)],a.ADMIN,'Later source')
    assert get('cfo/monthly?month=2026-11')['profitability']['status']=='stale'
    assert get('cfo/board-packs/'+pack['id']+'.json')['snapshot']==snapshot
    # Conditional workflow: typed AND/OR, preview, independent activation and duplicate-safe execution.
    wd=dict(key='urgent-delivery',expected_version=0,template='task_overdue',mode='all',enabled=True,action='review_case',conditions=[dict(field='priority',op='eq',value='urgent'),dict(field='days_since_due',op='ge',value='3')],threshold=1,run_minute=0,due_days=2,owner=member['staff']['email'],reason='Synthetic approved escalation policy')
    assert len(post('workflows/preview',wd)['matches'])==1
    assert len(post('workflows/preview',{**wd,'mode':'any'})['matches'])==2
    assert not get('workflows')['cases'];post('workflows/proposals',{**wd,'conditions':[dict(field='unsupported',op='eq',value='bad')]},422)
    w=post('workflows/proposals',wd);assert post('workflows/run',{})['created']==0
    post('workflows/proposals/'+w['id']+'/decision',dict(decision='approve',note='Self review'),403)
    post('workflows/proposals/'+w['id']+'/decision',dict(decision='approve',note='Reviewed scope'),client=reviewer,headers=rh)
    sent_count=len(sent);assert post('workflows/run',{})['created']==1 and post('workflows/run',{})['skipped']==1 and len(sent)==sent_count
    case=get('workflows')['cases'][0];post('workflows/cases/'+case['id']+'/decision',dict(decision='close',note='Source still active'),422)
    post('projects/tasks/'+task['id']+'/status',dict(status='blocked',note='Synthetic changed evidence'))
    assert post('workflows/run',{})['reassess']==1
    assert post('workflows/run',{})['created']==0
    assert get('workflows')['cases'][0]['current_fact']['status']=='blocked'
    post('projects/tasks/'+task['id']+'/status',dict(status='done',note='Synthetic completion'))
    assert post('workflows/run',{})['reassess']==1
    post('workflows/cases/'+case['id']+'/decision',dict(decision='close',note='Source reviewed after completion'),client=reviewer,headers=rh)
    assert get('workflows')['cases'][0]['status']=='closed'
    post('workflows/proposals/'+w['id']+'/suspend',dict(reason='Suspend policy'))
    # Companion: separate scoped secret and no cookie authority, owner-only employee records.
    for x in (emp,emp2):post('employees/'+x['id']+'/portal',dict(enabled=True))
    def employee_sign(e):
        client=TestClient(a.app);post('people/start',dict(email=e['email']),client=client,headers={});post('people/verify',dict(code=otp()),client=client,headers={});return client,{'X-CSRF-Token':get('people/state',client)['csrf']}
    worker,wh=employee_sign(emp);other_worker,oh=employee_sign(emp2)
    post('people/companion/pair',dict(name='Laptop',consent=False),422,worker,wh)
    device=post('people/companion/pair',dict(name='Laptop',consent=True),client=worker,headers=wh);token=device['token'];assert token not in json.dumps(get('people/companion',worker));assert not get('people/companion',other_worker)['devices'];assert worker.get('/api/profitability?month=2026-11').status_code==401
    post('people/companion/'+device['device_id']+'/revoke',{},404,other_worker,oh)
    ext=TestClient(a.app);auth={'Authorization':'Bearer '+token,'Origin':'chrome-extension://'+'a'*32}
    def pulse(state='active',expected=200,**extra):
        r=ext.post('/api/companion/pulse',headers=auth,json=dict(state=state,**extra));assert r.status_code==expected,r.text;return r.json()
    assert pulse()['status']=='inactive';pulse(expected=422,url='private-url')
    sess=post('people/check-in',{},client=worker,headers=wh)
    assert pulse()['status']=='sampled' and pulse()['status']=='rate_limited'
    post('people/pause',dict(attendance_id=sess['id'],action='pause'),client=worker,headers=wh);assert pulse()['status']=='inactive'
    post('people/pause',dict(attendance_id=sess['id'],action='resume'),client=worker,headers=wh)
    post('people/check-out',dict(id=sess['id']),client=worker,headers=wh);assert pulse()['status']=='inactive'
    own=get('people/companion',worker);assert own['samples'][0]['counts']['active']==1 and not get('people/companion',other_worker)['samples']
    assert worker.post('/api/companion/pulse',json={'state':'active'},headers=auth).status_code==401
    post('people/companion/'+device['device_id']+'/revoke',{},client=worker,headers=wh);pulse(expected=401)
    device2=post('people/companion/pair',dict(name='Second device',consent=True),client=worker,headers=wh);auth['Authorization']='Bearer '+device2['token']
    post('employees/'+emp['id']+'/portal',dict(enabled=False));pulse(expected=401)
    # Compare real immutable forecast creation date against target period, not the
    # historical base cutoff. Synthetic clock is moved after both target months.
    import store
    from types import SimpleNamespace
    with monkeypatch.context() as clock:
        clock.setattr(store,'time',SimpleNamespace(time=lambda:current.timestamp()))
        f=post('fpna/forecasts',dict(base_month='2026-11',reason='Synthetic scenario accuracy check',months=[dict(revenue='1000',operating_cost='300',payroll='100',collection_rate='100',supplier_payment_rate='100')]*2))
    assert not get('fpna/forecasts/'+f['id']+'/accuracy')['rows']
    with tx() as db:
        books.post(db,'synthetic_source','R20-JAN-REV','2027-01-15',[books.line('1100',80000),books.line('4200',credit=80000)],a.ADMIN,'Synthetic January revenue')
        books.post(db,'synthetic_source','R20-JAN-COST','2027-01-16',[books.line('5200',30000),books.line('1100',credit=30000)],a.ADMIN,'Synthetic January cost')
    monkeypatch.setattr(a,'today',lambda:date(2027,2,1))
    accuracy=get('fpna/forecasts/'+f['id']+'/accuracy');assert len(accuracy['rows'])==2
    assert accuracy['rows'][0]['classification']=='retrospective_or_in_period'
    assert accuracy['rows'][1]['classification']=='pre_period' and accuracy['rows'][1]['actual']['profit']==50000
    assert accuracy['metrics']['revenue']['count']==1 and accuracy['metrics']['revenue']['absolute_error_sum']==20000
    with tx() as db:books.post(db,'synthetic_source','R20-BASE-CHANGE','2026-11-25',[books.line('1100',1000),books.line('4200',credit=1000)],a.ADMIN,'Synthetic backdated correction')
    assert get('fpna/forecasts/'+f['id']+'/accuracy')['status']=='stale_base'
