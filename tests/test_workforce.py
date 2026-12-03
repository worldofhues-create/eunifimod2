import os, tempfile, hashlib, re, io
from datetime import datetime,date,timedelta,timezone
from zoneinfo import ZoneInfo
os.environ['DATA_DIR']=tempfile.mkdtemp();os.environ['COOKIE_SECURE']='0';os.environ['SESSION_KEY']='a'*64;os.environ['ADMIN_EMAIL']='workforce@example.test';pw='synthetic-password-for-tests';salt=b'6'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex();os.environ['TZ_NAME']='Asia/Kolkata';os.environ['SCHEDULER_ENABLED']='0';os.environ['AUTOMATION_ENABLED']='0';os.environ['WORKFORCE_AUTOMATION_ENABLED']='0'
from fixture_database import configure as configure_fixture_database
configure_fixture_database()
from fastapi.testclient import TestClient
from store import tx,add,all_of,by_id
import app as a
import workforce,operations,projects


def test_workforce_policy(monkeypatch):
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kwargs:sent.append(args))
    z=ZoneInfo('Asia/Kolkata');current=[datetime(2026,11,23,8,0,tzinfo=z)]
    monkeypatch.setattr(workforce,'clock',lambda:current[0].astimezone(timezone.utc));monkeypatch.setattr(operations,'stamp',lambda:current[0].astimezone(timezone.utc).isoformat());monkeypatch.setattr(a,'today',lambda:current[0].date())
    def at(day,h,m=0):current[0]=datetime(2026,11,day,h,m,tzinfo=z)
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    c=TestClient(a.app);assert c.get('/api/workforce').status_code==401
    assert c.post('/api/auth/start',json={'email':a.ADMIN,'password':pw}).status_code==200;assert c.post('/api/auth/verify',json={'code':otp()}).status_code==200
    h={'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    def post(path,body,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json=body);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    def get(path,client=c,status=200):
        r=client.get('/api/'+path);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    with tx() as db:
        contract=add(db,'contract',{'name':'Synthetic employment agreement'});e=add(db,'employee',dict(name='Employee A',email='worker-a@example.test',start='2026-11-01',status='active',gross=5000000,contract_id=contract['id'],people_enabled=True,people_version=1));other=add(db,'employee',dict(name='Employee B',email='worker-b@example.test',start='2026-11-01',status='active',gross=6000000,contract_id=contract['id'],people_enabled=True,people_version=1));project=projects.create_project(db,dict(code='P-TEST',name='Synthetic project',status='active',start='2026-11-23',end='2026-12-31',member_ids=[e['id']]),a.ADMIN);task=projects.create_task(db,dict(project_id=project['id'],employee_id=e['id'],status='todo',start='2026-11-23',due='2026-11-24',title='Complete fixture',code='T-TEST'),a.ADMIN)
    def sign_in(row):
        p=TestClient(a.app);post('people/start',{'email':row['email']},client=p,headers={});post('people/verify',{'code':otp()},client=p,headers={});return p,{'X-CSRF-Token':get('people/state',p)['csrf']}
    # people_state only uses employment / contract data; sign-in is actual OTP.
    p,ph=sign_in(e);q,qh=sign_in(other);assert len(get('people/projects',p)['tasks'])==1
    policy=dict(employee_id='',effective='2026-11-23',workdays=[0,1,2,3,4],start_min=540,end_min=1020,daily_minutes=450,break_allowance=30,grace=10,task_lead_days=1,reminder_min=600,max_pauses=1,escalate_after=2,basis='Synthetic approved policy, not a real contract',confirm=True,attendance_reminders=True,task_reminders=True,daily_reports=False,weekly_reports=True,monthly_reports=True,email_enabled=False,require_task_for_assignment=True)
    post('workforce/policies',{**policy,'effective':'2026-11-22'},422);post('workforce/policies',{**policy,'daily_minutes':480},422);pol=post('workforce/policies',policy);post('workforce/policies',policy,422);assert pol['weekly_minutes']==2250
    post('workforce/policies',{**policy,'employee_id':other['id'],'start_min':600,'end_min':1080,'effective':'2026-11-23'});assert get('people/policy',q)['policy']['start_min']==600
    assert q.get('/api/workforce').status_code==401
    with tx() as db:assignment=add(db,'assignment',dict(employee_id=e['id'],client_name='Synthetic engagement',service_name='Consulting',unit='hour',start='2026-11-23',end='2026-12-31',status='active'))
    post('people/timesheets',dict(assignment_id=assignment['id'],date='2026-11-23',start_min=540,end_min=600,break_minutes=0,report='Work without required task'),422,client=p,headers=ph)
    post('workforce/holidays',dict(date='2026-11-25',name='Synthetic holiday',confirm=True));leave=post('people/leave',dict(start='2026-11-26',end='2026-11-26',reason='Private fixture reason'),client=p,headers=ph);assert not get('people/policy',q)['leave'];post('workforce/leave/'+leave['id']+'/review',dict(decision='approved',note='Approved test leave',confirm=True));
    # Missing check-in at 09:11, task reminder at 10:00, late arrival and excessive break.
    at(23,9,11);assert post('workforce/run',{'confirm':True})['notices']==1;assert post('workforce/run',{'confirm':True})['notices']==0
    at(23,9,20);session=post('people/check-in',{'confirm':True},client=p,headers=ph);post('people/pause',dict(attendance_id=session['id'],action='pause',confirm=True),404,client=q,headers=qh)
    at(23,10);post('workforce/run',{'confirm':True});at(23,12);pause=post('people/pause',dict(attendance_id=session['id'],action='pause',confirm=True),client=p,headers=ph);post('people/pause',dict(attendance_id=session['id'],action='pause',confirm=True),422,client=p,headers=ph);at(23,12,50);post('people/pause',dict(attendance_id=session['id'],action='resume',confirm=True),client=p,headers=ph);at(23,13);post('people/pause',dict(attendance_id=session['id'],action='pause',confirm=True),client=p,headers=ph);at(23,13,10);post('people/pause',dict(attendance_id=session['id'],action='resume',confirm=True),client=p,headers=ph);at(23,16,30);post('people/check-out',dict(id=session['id'],confirm=True),client=p,headers=ph)
    at(23,17,15);r=get('workforce/report?start=2026-11-23&end=2026-11-23&employee_id='+e['id'])['days'][0];assert r['elapsed_minutes']==430 and r['break_minutes']==60 and r['net_presence_minutes']==370;assert {'late_check_in','early_check_out','excess_break','excess_pause_count','daily_presence_shortfall','timesheet_gap_review'}<=set(r['exceptions']);post('workforce/run',{'confirm':True});assert post('workforce/run',{'confirm':True})['notices']==0
    assert any(n['kind']=='task_digest' for n in get('people/policy',p)['notices']);assert not any(n['kind']=='task_digest' for n in get('people/policy',q)['notices']);assert 'Employee B' not in str(get('people/policy',p))
    # A legacy session with unknown break evidence is not judged as verified net presence.
    with tx() as db:add(db,'attendance',dict(employee_id=e['id'],start='2026-11-24T09:00:00+05:30',end='2026-11-24T17:00:00+05:30',status='closed',elapsed_seconds=28800,source='historical_import'))
    at(27,17,30);report=get('workforce/report?start=2026-11-23&end=2026-11-27&employee_id='+e['id']);days={x['date']:x for x in report['days']};assert days['2026-11-24']['net_presence_minutes'] is None and days['2026-11-25']['state']=='holiday' and days['2026-11-26']['state']=='approved_leave';assert report['employees'][0]['scheduled_minutes']==1350;post('workforce/run',{'confirm':True});assert any(n['kind']=='weekly_progress' for n in get('people/policy',p)['notices']);assert any(n['kind']=='manager_review' for n in get('people/policy',p)['notices'])
    at(30,10);assert post('workforce/run',{'confirm':True})['reports']==1;assert post('workforce/run',{'confirm':True})['reports']==0;snap=get('workforce')['reports'][0];data=get('workforce/reports/'+snap['id'])['data'];summary=next(x for x in data['employees'] if x['employee_id']==e['id']);assert summary['unknown_days']==1 and not summary['complete'] and summary['presence_shortfall_minutes'] is None
    other_summary=next(x for x in data['employees'] if x['employee_id']==other['id']);assert other_summary['complete'] and other_summary['presence_shortfall_minutes']==1800
    assert c.get('/api/workforce/report.csv?start=2026-11-23&end=2026-11-27').status_code==200;assert p.get('/api/workforce/reports/'+snap['id']).status_code==401;assert c.get('/api/workforce/reports/'+snap['id']+'/csv').status_code==200;assert p.get('/api/people/policy/reports/'+snap['id']+'/csv').status_code==200;assert 'Employee B' not in str(get('people/policy/reports/'+snap['id'],p))
    notice=get('workforce')['notices'][0];post('workforce/notices/'+notice['id']+'/acknowledge',{'confirm':True,'note':'Reviewed evidence only'});post('workforce/notices/'+notice['id']+'/acknowledge',{'confirm':True,'note':'Duplicate'},422)
    with tx() as db:assert not all_of(db,'journal') and not all_of(db,'payroll') and not all_of(db,'outbox')
    # Independent daily/monthly reporting and queue controls; scheduler path, not live mail.
    post('workforce/policies',{**policy,'effective':'2026-12-01','daily_reports':True,'email_enabled':True});current[0]=datetime(2026,12,1,10,0,tzinfo=z);post('workforce/run',{'confirm':True});assert any(x['kind']=='monthly' for x in get('workforce')['reports']);current[0]=datetime(2026,12,2,10,0,tzinfo=z);monkeypatch.setenv('WORKFORCE_AUTOMATION_ENABLED','1');a.run_schedule();assert any(x['kind']=='daily' for x in get('workforce')['reports']);assert post('workforce/run',{'confirm':True})['reports']==0
    with tx() as db:assert any(x['ref'].startswith('work:') for x in all_of(db,'outbox'));assert not all_of(db,'journal') and not all_of(db,'payroll')
    assert a.deliver_outbox()==0
    with tx() as db:
        pending=[x for x in all_of(db,'outbox') if x['ref'].startswith('work:') and x['to']==e['email']];assert pending and all(workforce.allow_queued_mail(db,x,a) for x in pending)
    monkeypatch.setenv('WORKFORCE_AUTOMATION_ENABLED','0')
    with tx() as db:assert not any(workforce.allow_queued_mail(db,x,a) for x in pending)
    monkeypatch.setenv('WORKFORCE_AUTOMATION_ENABLED','1')
    # Ensure UI is genuinely served, not just API.
    assert c.get('/workforce').status_code==200 and c.get('/workforce.js').status_code==200
    assert 'Policy & automation' in c.get('/').text and 'Pause session' in p.get('/people').text
    if os.getenv('CAPTURE_R07')=='1':
        from playwright.sync_api import sync_playwright
        import base64
        bridge="<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}}</script>"
        with sync_playwright() as runtime:
            browser=runtime.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
            def page(tc,path,width):
                pg=browser.new_page(viewport={'width':width,'height':1000});pg.set_default_timeout(5000);errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
                def call(url,method,headers,body):
                    r=tc.request(method,url,headers=headers,content=body if isinstance(body,str) else None);return {'status':r.status_code,'body':r.json()}
                pg.expose_function('testApi',call)
                html=tc.get(path).text.replace('<head>','<head>'+bridge,1).replace('<script src="/workforce.js"></script>','<script>'+tc.get('/workforce.js').text+'</script>') if path=='/workforce' else tc.get(path).text.replace('<head>','<head>'+bridge,1)
                html=html.replace('/brand-logo','data:image/png;base64,'+base64.b64encode((a.ROOT/'static/logo.png').read_bytes()).decode())
                pg.set_content(html,wait_until='domcontentloaded',timeout=10000);return pg,errs
            pg,errs=page(c,'/workforce',1440);pg.get_by_role('heading',name='Time, with accountability.').wait_for(timeout=10000);pg.screenshot(path='/mnt/data/Hue_Cycle_R07_Workforce_Policy.png');pg.locator('#reportform').scroll_into_view_if_needed();pg.locator('#reportform input[name=start]').fill('2026-11-23');pg.locator('#reportform input[name=end]').fill('2026-11-27');pg.get_by_role('button',name='Generate report').click();pg.get_by_text('Known presence',exact=True).wait_for(timeout=10000);pg.screenshot(path='/mnt/data/Hue_Cycle_R07_Workforce_Report.png');assert not errs,errs
            people,perrs=page(p,'/people',390);people.locator('#dock').wait_for(state='visible',timeout=5000);people.get_by_role('button',name='Policy',exact=True).click();people.get_by_role('heading',name='My completed reports').wait_for(timeout=10000);people.screenshot(path='/mnt/data/Hue_Cycle_R07_Employee_Policy.png');assert not perrs,perrs
            for target in [pg,people]:
                for width in [320,390,768,1440]:
                    target.set_viewport_size({'width':width,'height':1000});target.wait_for_timeout(100);assert target.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(width,target.evaluate('document.documentElement.scrollWidth'))
            browser.close()
