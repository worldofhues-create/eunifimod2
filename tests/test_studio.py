"""Reconstructed R08 workflow with isolated synthetic database and frozen clock."""
import os,tempfile,hashlib,re,json
from datetime import date,datetime,timezone
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='a'*64,ADMIN_EMAIL='studio@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',WORKFORCE_AUTOMATION_ENABLED='0',STUDIO_AUTOMATION_ENABLED='0',TZ_NAME='Asia/Kolkata')
os.environ.pop('DATABASE_URL',None)
pw='studio-fixture-password';salt=b'8'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from store import tx,add,save,all_of,by_id,by_ref
import app as a,studio,migration,projects,operations,books


def test_studio(monkeypatch):
    current=[datetime(2026,11,28,7,0,tzinfo=timezone.utc)]
    monkeypatch.setattr(studio,'clock',lambda:current[0]);monkeypatch.setattr(a,'today',lambda:studio.local(current[0]).date());sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    c=TestClient(a.app);assert c.get('/api/studio').status_code==401;assert c.post('/api/studio/run',json={'confirm':True}).status_code==401
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200
    h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json=d);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
    def rule(key,**changes):
        return dict(confirm=True,expected_version=0,enabled=True,email_enabled=True,threshold=studio.CATALOG[key][2],run_minute=0,minimum_amount='0',reason='Synthetic approved policy',**{}) | changes
    def config(key,**changes):return post('studio/rules/'+key,rule(key,**changes))
    assert len(get('studio')['catalog'])==11;assert get('studio')['rules']==[]
    with tx() as db:
        con=add(db,'contract',dict(name='Synthetic',pages=['Synthetic source'],sha='f'*64))
        cl=add(db,'client',dict(name='Client A',email='client@example.test',status='active',start='2026-10-01',end='2026-12-05',contract_id=con['id'],frequency='once'))
        e=add(db,'employee',dict(name='Employee A',email='worker@example.test',start='2026-10-01',status='active',gross=5000000,contract_id=con['id'],people_enabled=True,people_version=1))
        p=projects.create_project(db,dict(code='P1',name='Synthetic active project',start='2026-11-01',end='2026-12-31',member_ids=[e['id']],status='active'),a.ADMIN)
        t1=projects.create_task(db,dict(code='T1',title='Overdue fixture',project_id=p['id'],employee_id=e['id'],start='2026-11-01',due='2026-11-25'),a.ADMIN)
        t2=projects.create_task(db,dict(code='T2',title='Upcoming fixture',project_id=p['id'],employee_id=e['id'],start='2026-11-01',due='2026-11-30'),a.ADMIN)
        def invoice(ref,due):
            x=add(db,'invoice',dict(client_id=cl['id'],client_name=cl['name'],contract_id=con['id'],status='issued',issue_date='2026-10-31',due_date=due,gross=100000,base=100000,gst=0,received=0,confirmed_tds=0,expected_tds=1000,expected_balance=99000,balance=100000,deferred=False),ref);books.invoice(db,x,a.ADMIN);return x
        i1=invoice('INV-OVERDUE','2026-11-01');i2=invoice('INV-UPCOMING','2026-11-30')
        line=add(db,'bank_line',dict(status='unmatched',date='2026-11-20',reference='BANK-FIXTURE',net=30000),'bank-fixture')
        # Prior-month CFO can operate on the same transaction; no nested connection or lock.
        cf=books.statements(db,'2026-11-01','2026-11-28')['cash_flow']
        f=add(db,'forecast',dict(as_of='2026-11-28',opening_cash=cf['closing'],unmapped=cf['unmapped'],reserve=500000,weekly=[],scenarios={'downside':{'reserve_gap':500000}}))
    pclient=TestClient(a.app);post('people/start',{'email':e['email']},client=pclient,headers={});post('people/verify',{'code':otp()},client=pclient,headers={});ph={'X-CSRF-Token':get('people/state',pclient)['csrf']};assert pclient.get('/api/studio').status_code==401;post('studio/run',{'confirm':True},401,client=pclient,headers=ph)
    # Server-side field policies: do not rely on HTML required attributes.
    def field(form,fields,v=0):return post('studio/fields',dict(form=form,required_fields=fields,expected_version=v,reason='Synthetic policy',confirm=True))
    field('project',['description']);field('task',['employee_id','estimate_minutes']);field('timesheet',['task_id']);field('client',['address']);post('studio/fields',dict(form='project',required_fields=['name'],expected_version=1,reason='Cannot redefine core',confirm=True),422)
    newp=dict(code='P2',name='Valid project',start='2026-11-01',end='2026-12-31',status='active',member_ids=[e['id']],confirm=True)
    post('projects',newp,422);p2=post('projects',{**newp,'description':'Approved scope'})
    newt=dict(project_id=p2['id'],code='T3',title='Task fixture',start='2026-11-01',due='2026-12-30',employee_id=e['id'],confirm=True)
    post('projects/tasks',newt,422);t3=post('projects/tasks',{**newt,'estimate_minutes':'90'});post('projects/tasks/'+t3['id']+'/assign',dict(confirm=True,note='Attempt clear',employee_id=''),422)
    post('clients',{},422)
    post('people/timesheets',dict(date='2026-11-28',start_min=540,end_min=600,report='No task'),422,client=pclient,headers=ph)
    post('people/timesheets',dict(date='2026-11-28',start_min=540,end_min=600,report='Approved fixture',task_id=t3['id']),client=pclient,headers=ph)
    # Canonical migration uses the same validator; preview has no committed side effects.
    raw=b'external_id,code,name,start,end,status\nP-IMPORT,P-IMPORT,Missing description,2026-11-01,2026-12-31,active\n'
    stage=c.post('/api/migration/stage',headers=h,data={'dataset':'projects'},files={'file':('projects.csv',raw,'text/csv')});assert stage.status_code==200,stage.text;assert stage.json()['status']=='exceptions';assert 'Scope description' in str(stage.json()['review']['errors'])
    # Rule configuration is explicit, versioned, with CSRF and strict allowlist.
    post('studio/rules/task_due',rule('task_due'),403,headers={});post('studio/rules/unknown',rule('task_due'),422);post('studio/rules/task_due',rule('task_due',enabled='true'),422);post('studio/rules/cfo_monthly',rule('cfo_monthly',threshold=0),422)
    for key in studio.CATALOG:
        if key!='cfo_board':config(key)
    post('studio/rules/task_due',rule('task_due'),422)
    for key in studio.CATALOG:
        if key=='cfo_board':continue
        preview=get('studio/preview/'+key);assert preview['read_only'] and preview['matches'],(key,preview)
    assert not get('studio')['history'];assert not get('cfo/snapshots')
    before=len(sent);result=post('studio/run',{'confirm':True});assert result=={'created':10,'skipped':0,'failed':0,'reports':1},result
    assert len(sent)==before;assert len(get('studio')['history'])==10;assert len(get('cfo/snapshots'))==1;assert post('studio/run',{'confirm':True})=={'created':0,'skipped':10,'failed':0,'reports':0}
    # Explicit global flag + eligibility on queued notices; stale data/version suppresses send.
    with tx() as db:
        out=all_of(db,'outbox');assert len(out)==10;assert not studio.allow_queued_mail(db,out[0],a)
    monkeypatch.setenv('STUDIO_AUTOMATION_ENABLED','1')
    with tx() as db:
        execution=by_ref(db,'studio_execution','task_overdue:2026-11-28');queued=by_ref(db,'outbox','studio:'+execution['id']);assert studio.allow_queued_mail(db,queued,a);t=by_id(db,'task',t1['id']);t['status']='done';save(db,'task',t);assert not studio.allow_queued_mail(db,queued,a)
        execution=by_ref(db,'studio_execution','collection_due:2026-11-28');queued2=by_ref(db,'outbox','studio:'+execution['id']);assert studio.allow_queued_mail(db,queued2,a)
    config('collection_due',expected_version=1,enabled=False)
    with tx() as db:assert not studio.allow_queued_mail(db,queued2,a)
    assert len(get('studio')['rule_versions'])==11
    # Scheduler on next day; reports don't duplicate. Original snapshot is unchanged.
    current[0]=datetime(2026,11,29,7,0,tzinfo=timezone.utc)
    assert a.run_schedule()==0
    assert len(get('cfo/snapshots'))==1;assert not get('studio')['failures']
