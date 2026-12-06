"""R21 HRMS, resource planning and telemetry retention on synthetic records."""
import os,tempfile,hashlib,re,io
from datetime import date,datetime,timezone
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='f'*64,ADMIN_EMAIL='r21-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test fixture',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F',TZ_NAME='Asia/Kolkata')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-r21-owner-password';salt=b'Y'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from docx import Document
import app as a,workforce,operations,hrms
from store import tx,all_of,add,by_id

def test_hrms_and_capacity(monkeypatch):
    current=[datetime(2026,12,7,6,tzinfo=timezone.utc)]
    monkeypatch.setattr(workforce,'clock',lambda:current[0]);monkeypatch.setattr(a,'today',lambda:workforce.day_now());monkeypatch.setattr(operations,'stamp',lambda:current[0].isoformat())
    sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    c=TestClient(a.app)
    def otp():return re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)
    def sign(client,addr,p):
        assert client.post('/api/auth/start',json={'email':addr,'password':p}).status_code==200
        assert client.post('/api/auth/verify',json={'code':otp()}).status_code==200
        return {'X-CSRF-Token':client.get('/api/session').json()['csrf']}
    h=sign(c,a.ADMIN,pw)
    def post(path,d,expected=200,client=c,headers=h):
        r=client.post('/api/'+path,json={**d,'confirm':True},headers=headers);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
    def get(path,client=c):
        r=client.get('/api/'+path);assert r.status_code==200,(path,r.status_code,r.text);return r.json()
    member=post('identity/staff',dict(name='Synthetic reviewer',email='r21-review@example.test',role='administrator'));rev=TestClient(a.app);rh=sign(rev,member['staff']['email'],member['temporary_password'])
    post('identity/password',dict(current_password=member['temporary_password'],password='r21-independent-password'),client=rev,headers=rh);rh=sign(rev,member['staff']['email'],'r21-independent-password')
    quotes=dict(party='Synthetic employment agreement',salary='Monthly gross salary INR 10000',duration='Employment from November 2026');doc=Document()
    for q in quotes.values():doc.add_paragraph(q)
    b=io.BytesIO();doc.save(b);r=c.post('/api/contracts',headers=h,files={'file':('synthetic.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert r.status_code==200,r.text
    ev={k:{'page':1,'quote':v} for k,v in quotes.items()};ed=dict(contract_id=r.json()['id'],name='Employee A',email='a-r21@example.test',gross='10000',start='2026-11-01',approved=True,evidence=ev)
    emp=post('employees',ed);emp2=post('employees',{**ed,'name':'Employee B','email':'b-r21@example.test'})
    for e in (emp,emp2):post('employees/'+e['id']+'/portal',dict(enabled=True))
    def employee_sign(e):
        client=TestClient(a.app);post('people/start',dict(email=e['email']),client=client,headers={});post('people/verify',dict(code=otp()),client=client,headers={});return client,{'X-CSRF-Token':get('people/state',client)['csrf']}
    worker,wh=employee_sign(emp);other,oh=employee_sign(emp2)
    assert worker.get('/api/hrms').status_code==401 and other.get('/api/projects/capacity?start=2026-12-07&end=2026-12-09').status_code==401
    policy=dict(employee_id='',effective='2026-12-07',workdays=[0,1,2,3,4],start_min=540,end_min=1020,daily_minutes=450,break_allowance=30,grace=10,task_lead_days=1,reminder_min=600,max_pauses=3,escalate_after=2,basis='Synthetic approved policy',attendance_reminders=True,task_reminders=True,daily_reports=False,weekly_reports=True,monthly_reports=True,email_enabled=False,require_task_for_assignment=False)
    post('workforce/policies',policy)
    # Only independently reviewed grants are available; pending requests reserve units.
    grant=post('hrms/grants',dict(employee_id=emp['id'],year=2026,category='annual',units=5,reason='Approved synthetic allowance'))
    post('hrms/grants/'+grant['id']+'/decision',dict(decision='approve',note='Self approval'),403)
    post('hrms/grants/'+grant['id']+'/decision',dict(decision='approve',note='Reviewed allowance'),client=rev,headers=rh)
    def balance():return next(x for x in get('people/hrms',worker)['balances'] if x['category']=='annual')
    assert balance()['available_units']==5 and not any(x['category']=='annual' for x in get('people/hrms',other)['balances'])
    # Dated roster for Tuesday, holiday Wednesday, first-half leave Thursday.
    roster=post('hrms/rosters',dict(employee_id=emp['id'],date='2026-12-08',working=True,start_min=600,end_min=960,daily_minutes=330,break_allowance=30,reason='Synthetic shorter shift'))
    post('hrms/rosters/'+roster['id']+'/decision',dict(decision='approve',note='Reviewed roster'),client=rev,headers=rh)
    post('workforce/holidays',dict(date='2026-12-09',name='Synthetic holiday'))
    post('people/leave',dict(start='2026-12-10',end='2026-12-10',reason='Must select category'),422,worker,wh)
    leave=post('people/leave',dict(start='2026-12-10',end='2026-12-10',category='annual',portion='first_half',reason='Personal leave'),client=worker,headers=wh)
    assert leave['charged_units']==1 and balance()['reserved_units']==1 and balance()['available_units']==4
    post('people/leave',dict(start='2026-12-11',end='2026-12-15',category='annual',portion='full',reason='Exceeds balance'),422,worker,wh)
    full=post('people/leave',dict(start='2026-12-11',end='2026-12-14',category='annual',portion='full',reason='Weekend not charged'),client=worker,headers=wh);assert full['charged_dates']==['2026-12-11','2026-12-14'] and full['charged_units']==4 and balance()['available_units']==0
    post('workforce/leave/'+full['id']+'/review',dict(decision='rejected',note='Rejected synthetic request'));assert balance()['available_units']==4
    post('workforce/leave/'+leave['id']+'/review',dict(decision='approved',note='Approved synthetic half day'));assert balance()['approved_units']==1 and balance()['reserved_units']==0
    post('hrms/rosters',dict(employee_id=emp['id'],date='2026-12-10',working=False,reason='Overlaps leave'),422)
    assert len(get('people/hrms',worker)['rosters'])==1 and not get('people/hrms',other)['rosters']
    # Project task estimate is distributed over the complete work window; capacity includes roster, holiday, half day.
    project=post('projects',dict(code='R21-P',name='Synthetic delivery',member_ids=[emp['id']],start='2026-12-07',end='2026-12-31',status='active'))
    task=post('projects/tasks',dict(project_id=project['id'],code='T1',title='Estimated delivery',employee_id=emp['id'],start='2026-12-08',due='2026-12-10',estimate_minutes=1110))
    q=get('projects/capacity?start=2026-12-08&end=2026-12-10');rows=[x for x in q['days'] if x['employee_id']==emp['id']];assert [x['capacity_minutes'] for x in rows]==[330,0,225];assert [x['demand_minutes'] for x in rows]==[660,0,450];assert sum(x['overload_minutes'] for x in rows)==555
    # Unconfigured employee schedule remains unknown and parent estimate is not double counted.
    parent=post('projects/tasks',dict(project_id=project['id'],code='T2',title='Parent',employee_id=emp['id'],start='2026-12-08',due='2026-12-10',estimate_minutes=1000));child=post('projects/tasks',dict(project_id=project['id'],code='T2a',title='Leaf',parent_id=parent['id'],employee_id=emp['id'],start='2026-12-08',due='2026-12-10',estimate_minutes=100))
    q=get('projects/capacity?start=2026-12-08&end=2026-12-10');assert next(x for x in q['issues'] if x['id']==parent['id'])['reason']=='parent_estimate_excluded';assert sum(x['demand_minutes'] for x in q['days'] if x['employee_id']==emp['id'])==1210
    # Raw legacy session is unknown until reviewed evidence; correction changes only report view.
    current[0]=datetime(2026,12,11,6,tzinfo=timezone.utc)
    with tx() as db:raw=add(db,'attendance',dict(employee_id=emp['id'],start='2026-12-08T10:00:00+05:30',end='2026-12-08T16:00:00+05:30',status='closed',elapsed_seconds=21600,source='historical_import'))
    reportpath='workforce/report?start=2026-12-08&end=2026-12-10&employee_id='+emp['id']
    assert get(reportpath)['days'][0]['net_presence_minutes'] is None
    correction=post('people/hrms/corrections',dict(date='2026-12-08',present=True,start_min=600,end_min=960,break_minutes=30,pause_count=1,reason='Verified signed attendance log'),client=worker,headers=wh)
    assert not get('people/hrms',other)['corrections'];post('hrms/corrections/'+correction['id']+'/decision',dict(decision='approve',note='Reviewed signed record'))
    after=get(reportpath)['days'];assert after[0]['net_presence_minutes']==330 and after[0]['correction_id']==correction['id'] and after[0]['scheduled_minutes']==330 and after[2]['scheduled_minutes']==225
    with tx() as db:assert by_id(db,'attendance',raw['id'])==raw and not all_of(db,'journal') and not all_of(db,'payroll')
    post('people/hrms/corrections',dict(date='2026-12-08',present=True,start_min=600,end_min=960,break_minutes=30,pause_count=1,reason='Duplicate evidence'),422,worker,wh)
    with tx() as db:add(db,'attendance',dict(employee_id=emp['id'],start='2026-12-08T17:00:00+05:30',end='2026-12-08T18:00:00+05:30',status='closed',elapsed_seconds=3600,source='historical_import'))
    after=get(reportpath)['days'][0];assert after['correction_stale'] and 'attendance_correction_stale' in after['exceptions'] and after['net_presence_minutes'] is None
    # Optional telemetry retention/erase never deletes attendance or other employee's current samples.
    with tx() as db:
        for e,dt in [(emp,'2026-10-01'),(emp,'2026-12-10'),(emp2,'2026-12-10')]:add(db,'companion_sample',dict(employee_id=e['id'],date=dt,device_id='fixture',attendance_id=raw['id'],counts={'active':1},last_sample=0))
    assert len(get('people/companion',worker)['samples'])==1
    assert post('people/companion/delete-samples',{},client=worker,headers=wh)['deleted']==1
    assert len(get('people/companion',other)['samples'])==1
    with tx() as db:assert len(all_of(db,'attendance'))==2 and not all_of(db,'journal')
    assert c.get('/hrms').status_code==200 and worker.get('/people/hrms').status_code==200 and worker.get('/hrms').status_code==401
    if os.getenv('CAPTURE_R21')=='1':
        from playwright.sync_api import sync_playwright
        from pathlib import Path
        out=Path(os.getenv('CAPTURE_DIR','./test-captures'));out.mkdir(exist_ok=True,parents=True)
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            for client,path,heading in ((c,'/hrms','Plan people, not assumptions.'),(worker,'/people/hrms','My time, my evidence.')):
                page=browser.new_page(viewport={'width':1440,'height':900});errs=[];page.on('pageerror',lambda e:errs.append(str(e)))
                def call(dest,method,headers,body):
                    r=client.request(method,dest,headers=headers,content=body if isinstance(body,str) else None)
                    return {'status':r.status_code,'body':r.json()}
                page.expose_function('testApi',call)
                bridge="<script>window.fetch=async(path,opts={})=>{let r=await window.testApi(path,opts.method||'GET',opts.headers||{},opts.body||null);return {status:r.status,ok:r.status>=200&&r.status<300,json:async()=>r.body}};</script>"
                html=client.get(path).text.replace('<head>','<head>'+bridge,1).replace('<script src="/hrms.js"></script>','<script>'+client.get('/hrms.js').text+'</script>');page.set_content(html,wait_until='domcontentloaded');page.get_by_role('heading',name=heading,exact=True).wait_for(timeout=10000)
                if path=='/hrms':
                    page.locator('#capacityform input[name=start]').fill('2026-12-11');page.locator('#capacityform input[name=end]').fill('2026-12-15');page.get_by_role('button',name='Calculate workload').click();page.get_by_role('heading',name='Work board').wait_for(timeout=10000)
                    page.locator('#grant select[name=employee_id]').select_option(emp['id']);page.locator('#grant textarea[name=reason]').fill('Browser synthetic entitlement request');page.locator('#grant input[name=confirm]').check();page.get_by_role('button',name='Prepare entitlement').click();page.wait_for_function("document.querySelector('#grant textarea').value===''",timeout=10000)
                for width in (1440,768,390,320):
                    page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(path,width);assert not errs,errs
                    if width in (1440,390):page.screenshot(path=str(out/('R21_'+('Admin' if path=='/hrms' else 'Employee')+'_'+str(width)+'.png')),full_page=True)
                page.close()
            browser.close()
