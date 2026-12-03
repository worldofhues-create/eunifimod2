"""R03/R04: controlled commercial, workforce, AP and planning workflows.
All writes use the existing serialized transaction and posting kernel.
"""
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import calendar, hashlib, hmac, json, os, re, secrets, time
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from engine import Invalid, money, rate, pct, calculate, iso, clean, bounds_int, check_evidence, month_date, email
from store import tx, all_of, by_id, by_ref, add, save, audit, sec_get, sec_set, sec_del, get_blob
import books


def check(d):
    if d.get('confirm') is not True: raise Invalid('Explicit verification and approval required.')

def unique(c,kind,ref):
    if by_ref(c,kind,ref): raise Invalid('Reference already exists.')

def actual_date(v,today):
    dt=iso(v)
    if dt>today:raise Invalid('Actual event date cannot be in the future.')
    return dt

def rounded(p,minutes):return int((Decimal(p)*minutes/60).quantize(Decimal('1'),rounding=ROUND_HALF_UP))

def stamp():return datetime.now(timezone.utc).isoformat()

def loc(d):
    """Optional, explicitly submitted, event-only location. Not proof of work."""
    if d.get('location') is None:return None
    if d.get('location_consent') is not True:raise Invalid('Location submission requires explicit consent.')
    l=d['location'];out={}
    if not isinstance(l,dict):raise Invalid('Invalid location.')
    for key,lo,hi in [('latitude',-90,90),('longitude',-180,180),('accuracy',0,100000)]:
        try:v=Decimal(str(l[key]))
        except (KeyError,InvalidOperation,TypeError):raise Invalid('Invalid location.')
        if not v.is_finite() or not lo<=v<=hi:raise Invalid('Invalid location bounds.')
        # coarse event-only coordinate precision; no continuous trail
        out[key]=float(v.quantize(Decimal('.001') if key!='accuracy' else Decimal('1')))
    return out

def work_metrics(c,start,end):
    ts=[t for t in all_of(c,'timesheet') if t['status']=='approved' and start<=t['date']<=end]
    allocations={};by_emp={};capacities={x['employee_id']:x for x in all_of(c,'cost_rate') if x['month']==start[:7]}
    for t in ts:
        if t.get('client_id'):
            a=allocations.setdefault(t['client_id'],{'approved_minutes':0,'billable_minutes':0,'allocated_cost':0,'unpriced_minutes':0})
            a['approved_minutes']+=t['minutes'];a['billable_minutes']+=t['billable_minutes'];a['allocated_cost']+=t.get('allocated_cost') or 0
            if t.get('allocated_cost') is None:a['unpriced_minutes']+=t['minutes']
        e=by_emp.setdefault(t['employee_id'],{'employee_id':t['employee_id'],'approved_minutes':0,'billable_minutes':0,'allocated_cost':0,'unpriced_minutes':0})
        e['approved_minutes']+=t['minutes'];e['billable_minutes']+=t['billable_minutes'];e['allocated_cost']+=t.get('allocated_cost') or 0
        if t.get('allocated_cost') is None:e['unpriced_minutes']+=t['minutes']
    employees=[e for e in all_of(c,'employee') if e['status']=='active' and e['start']<=end]
    for e in employees:
        row=by_emp.setdefault(e['id'],{'employee_id':e['id'],'approved_minutes':0,'billable_minutes':0,'allocated_cost':0,'unpriced_minutes':0});row['name']=e['name'];cap=capacities.get(e['id']);row['capacity_minutes']=cap['capacity_minutes'] if cap else None
    total=sum(r['approved_minutes'] for r in by_emp.values());bill=sum(r['billable_minutes'] for r in by_emp.values());full=end==month_date(start[:7],31).isoformat() and start.endswith('-01');capacity=sum(r['capacity_minutes'] or 0 for r in by_emp.values());complete=bool(by_emp) and all(r.get('capacity_minutes') is not None for r in by_emp.values())
    return {'approved_minutes':total,'billable_minutes':bill,'capacity_minutes':capacity if complete and full else None,'utilisation_pct':round(100*bill/capacity,2) if complete and full and capacity else None,'allocation':allocations,'employees':list(by_emp.values()),'coverage':'Approved time only. Cost is managerial allocation, not an additional ledger expense. Monthly capacity utilisation shown only for completed months with capacity for all active workers.'}

def forecast_model(opening,weekly,reserve,down_bps,up_bps,expense_bps):
    output={}
    for label,receipt_multiplier,cost_multiplier in [('base',10000,10000),('downside',down_bps,expense_bps),('upside',up_bps,10000)]:
        balance=opening;rows=[]
        for w in weekly:
            received=pct(w['collections'],receipt_multiplier)+w['other_in'];out=pct(w['operating_out'],cost_multiplier)+w['tax_out']+w['financing_out']
            balance+=received-out;rows.append(dict(week=w['week'],receipts=received,outflows=out,closing=balance))
        minimum=min([opening]+[r['closing'] for r in rows]);output[label]=dict(rows=rows,minimum=minimum,closing=balance,reserve_gap=max(0,reserve-minimum))
    return output

def install(a):
    app=a.app
    def actor(r):return a.get_actor(r)['email']
    def now():return a.today().isoformat()
    def must(c,k,id):return a.must(c,k,id)
    def own(c,kind,id,emp):
        row=by_id(c,kind,id)
        if not row or row.get('employee_id')!=emp:raise HTTPException(404,'Record not found.')
        return row

    @app.post('/api/services')
    def create_service(r:Request,d:dict):
        who=actor(r);check(d);code=clean(d.get('code',''),30).upper();name=clean(d.get('name',''),160);unit=d.get('unit')
        if not re.fullmatch('[A-Z0-9-]{1,30}',code) or unit not in ('hour','milestone'):raise Invalid('Use a unique service code and unit.')
        with tx() as c:
            unique(c,'service',code);row=add(c,'service',dict(name=name,unit=unit,description=clean(d.get('description',''),500),status='active'),code);audit(c,who,'service.create',row['id']);return row

    @app.post('/api/commercial/plans')
    def create_plan(r:Request,d:dict):
        who=actor(r);check(d);start,end=iso(d.get('start')),iso(d.get('end'));amount=money(d.get('rate'));ref=clean(d.get('reference',''),100)
        if not amount or start>end:raise Invalid('Positive rate and valid contract window required.')
        with tx() as c:
            client=must(c,'client',d.get('client_id'));service=must(c,'service',d.get('service_id'));contract=must(c,'contract',client['contract_id'])
            if client['status']!='active' or client['frequency']!='advanced':raise Invalid('Rate plans require an advanced-billing agreement; legacy fixed-fee billing is not mixed with metered work.')
            if not client['start']<=start<=end<=client['end']:raise Invalid('Rate plan outside approved contract term.')
            ev=check_evidence(contract['pages'],d.get('evidence'),['rate','scope']);cap=money(d.get('ceiling'))
            if not cap or (service['unit']=='milestone' and cap!=amount):raise Invalid('Use an explicit positive fee ceiling; milestone ceiling equals agreed fee.')
            if any(x['client_id']==client['id'] and x['contract_id']==contract['id'] and x['service_id']==service['id'] and x['start']<=end and x['end']>=start for x in all_of(c,'rate_plan')):raise Invalid('Overlapping plan for this service and agreement.')
            unique(c,'rate_plan',client['id']+':'+ref.casefold());row=add(c,'rate_plan',dict(client_id=client['id'],service_id=service['id'],service_name=service['name'],contract_id=contract['id'],contract_sha=contract['sha'],unit=service['unit'],rate=amount,ceiling=cap,start=start,end=end,evidence=ev,label=ref,status='active',approved_by=who),client['id']+':'+ref.casefold());audit(c,who,'plan.approve',row['id']);return row

    @app.post('/api/commercial/milestones')
    def accept_milestone(r:Request,d:dict):
        who=actor(r);check(d);dt=actual_date(d.get('date'),now())
        with tx() as c:
            p=must(c,'rate_plan',d.get('plan_id'));cl=must(c,'client',p['client_id'])
            if p['status']!='active' or p['unit']!='milestone' or not p['start']<=dt<=p['end'] or cl['contract_id']!=p['contract_id']:raise Invalid('Milestone plan/date is not eligible.')
            unique(c,'milestone',p['id']);row=add(c,'milestone',dict(plan_id=p['id'],client_id=p['client_id'],date=dt,description=clean(d.get('description',''),300),evidence=clean(d.get('evidence',''),800),amount=p['rate'],status='accepted',approved_by=who,invoice_id=None),p['id']);audit(c,who,'milestone.accept',row['id']);return row

    @app.post('/api/work/cost-rates')
    def cost_rate(r:Request,d:dict):
        who=actor(r);check(d);month=clean(d.get('month',''),7);month_date(month,1);amount=money(d.get('hourly_cost'));cap=bounds_int(d.get('capacity_minutes'),1,44640)
        if not amount:raise Invalid('Loaded cost rate must be positive.')
        with tx() as c:
            e=must(c,'employee',d.get('employee_id'));key=e['id']+':'+month;unique(c,'cost_rate',key);row=add(c,'cost_rate',dict(employee_id=e['id'],month=month,hourly_cost=amount,capacity_minutes=cap,basis=clean(d.get('basis',''),500),approved_by=who),key);audit(c,who,'work.cost_rate',row['id']);return row

    def people_actor(r):
        token=r.cookies.get('hcf_people','')
        if not token or len(token)>100:raise HTTPException(401,'Employee sign in required.')
        with tx() as c:
            s=sec_get(c,'people:'+a.digest(token));e=by_id(c,'employee',s['employee_id']) if s else None
            if not e or e['status']!='active' or not e.get('people_enabled') or s['version']!=e.get('people_version') or s['email']!=e['email']:raise HTTPException(401,'Employee sign in required.')
        if r.method not in ('GET','HEAD') and not hmac.compare_digest(s['csrf'],r.headers.get('x-csrf-token','')):raise HTTPException(403,'Invalid request token.')
        return s

    a.people_actor=people_actor

    @app.post('/api/employees/{id}/portal')
    def invite(r:Request,id:str,d:dict):
        who=actor(r);check(d)
        if type(d.get('enabled'))!=bool:raise Invalid('Specify access state.')
        with tx() as c:
            e=must(c,'employee',id);e['people_enabled']=d['enabled'];e['people_version']=secrets.token_hex(16);save(c,'employee',e);audit(c,who,'people.access',id)
            if d['enabled']:a.queue(c,'people:'+id+':'+e['people_version'],e['email'],'Hue Cycle Labs | Work & People','Sign in to your private employee workspace at '+os.getenv('PUBLIC_ORIGIN','')+'/people.')
            return {'enabled':e['people_enabled']}

    @app.get('/people')
    def people_home(r:Request):return HTMLResponse((a.ROOT/'static/people.html').read_text())

    @app.post('/api/people/start')
    def people_start(r:Request,d:dict):
        a.origin_guard(r);addr=email(d.get('email',''));ip=r.client.host if r.client else 'unknown'
        if not a.mail.configured():raise HTTPException(503,'Verification email is not configured.')
        challenge=secrets.token_urlsafe(32);code=f'{secrets.randbelow(1000000):06d}'
        with tx() as c:
            a.rate_limit(c,'people-ip:'+a.digest(ip),20,900);a.rate_limit(c,'people-account:'+a.digest(addr),5,900)
            e=next((x for x in all_of(c,'employee') if x['email']==addr and x.get('people_enabled') and x['status']=='active'),None)
            if e:sec_set(c,'people-otp:'+a.digest(challenge),dict(employee_id=e['id'],email=addr,version=e['people_version'],code=a.digest(challenge+':'+code),attempts=0,expires=int(time.time()+300)),300)
        if e:
            try:a.mail.send(addr,'Hue Cycle Labs | Work verification','Your one-time code is '+code+'. It expires in five minutes. Do not share it.')
            except Exception:
                with tx() as c:sec_del(c,'people-otp:'+a.digest(challenge))
        res=JSONResponse({'status':'otp_requested'});res.set_cookie('hcf_people_challenge',challenge,httponly=True,secure=a.SECURE,samesite='strict',max_age=300,path='/');return res

    @app.post('/api/people/verify')
    def people_verify(r:Request,d:dict):
        a.origin_guard(r);challenge=r.cookies.get('hcf_people_challenge','');code=str(d.get('code',''))
        if not challenge or len(challenge)>100 or not re.fullmatch(r'\d{6}',code):raise HTTPException(401,'Invalid or expired code.')
        key='people-otp:'+a.digest(challenge);token=None
        with tx() as c:
            s=sec_get(c,key);e=by_id(c,'employee',s['employee_id']) if s else None
            if s and s['attempts']<5 and e and e['status']=='active' and e.get('people_enabled') and s['version']==e.get('people_version') and s['email']==e['email']:
                if hmac.compare_digest(s['code'],a.digest(challenge+':'+code)):
                    token=secrets.token_urlsafe(32);sec_del(c,key);sec_set(c,'people:'+a.digest(token),dict(employee_id=e['id'],email=e['email'],version=e['people_version'],csrf=secrets.token_urlsafe(32)),8*3600);audit(c,e['email'],'people.login',e['id'])
                else:s['attempts']+=1;sec_set(c,key,s,max(1,s['expires']-int(time.time())))
        if not token:raise HTTPException(401,'Invalid or expired code.')
        res=JSONResponse({'status':'signed_in'});res.delete_cookie('hcf_people_challenge',path='/');res.set_cookie('hcf_people',token,httponly=True,secure=a.SECURE,samesite='strict',max_age=8*3600,path='/');return res

    @app.post('/api/people/logout')
    def people_logout(r:Request):
        s=people_actor(r)
        with tx() as c:sec_del(c,'people:'+a.digest(r.cookies['hcf_people']));audit(c,s['email'],'people.logout',s['employee_id'])
        res=JSONResponse({'ok':True});res.delete_cookie('hcf_people',path='/');return res

    @app.post('/api/work/assignments')
    def assign(r:Request,d:dict):
        who=actor(r);check(d);start,end=iso(d.get('start')),iso(d.get('end'))
        if start>end:raise Invalid('Invalid allocation dates.')
        with tx() as c:
            e=must(c,'employee',d.get('employee_id'));p=must(c,'rate_plan',d.get('plan_id'));cl=must(c,'client',p['client_id'])
            if e['status']!='active' or p['status']!='active' or cl['contract_id']!=p['contract_id'] or start<e['start'] or not p['start']<=start<=end<=p['end']:raise Invalid('Assignment outside employee or plan dates.')
            ref=e['id']+':'+p['id']+':'+start;unique(c,'assignment',ref)
            if any(x['employee_id']==e['id'] and x['plan_id']==p['id'] and x['start']<=end and x['end']>=start for x in all_of(c,'assignment')):raise Invalid('Overlapping assignment.')
            row=add(c,'assignment',dict(employee_id=e['id'],plan_id=p['id'],client_id=cl['id'],client_name=cl['name'],service_name=p['service_name'],unit=p['unit'],start=start,end=end,status='active'),ref);audit(c,who,'work.assign',row['id']);return row

    @app.get('/api/people/state')
    def people_state(r:Request):
        s=people_actor(r);id=s['employee_id']
        with tx() as c:
            e=must(c,'employee',id);rows=lambda k:[x for x in all_of(c,k) if x.get('employee_id')==id];pay=rows('payroll');ts=rows('timesheet');sessions=rows('attendance');assignments=rows('assignment');return dict(csrf=s['csrf'],employee={k:e[k] for k in ['name','email','start','gross']},assignments=[{k:x[k] for k in ['id','client_name','service_name','unit','start','end','status']} for x in assignments],timesheets=[{k:x.get(k) for k in ['id','date','start_min','end_min','break_minutes','minutes','billable_minutes','report','status','review_note','invoice_id','task_id','project_id']} for x in ts],attendance=sessions,payroll=[{k:x.get(k) for k in ['period','gross','earnings','deductions','reimbursements','net','status','pdf_id','payslip_ref']} for x in pay if x['status']=='paid'],today=now(),contract_name=must(c,'contract',e['contract_id'])['name'])

    @app.get('/api/people/files/{id}')
    def people_file(r:Request,id:str):
        s=people_actor(r)
        with tx() as c:
            if not any(x['employee_id']==s['employee_id'] and x['status']=='paid' and x['pdf_id']==id for x in all_of(c,'payroll')):raise HTTPException(404,'Record not found.')
            b=get_blob(c,id)
            if not b:raise HTTPException(404,'Record not found.')
            return Response(b.data,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="payslip.pdf"'})

    @app.post('/api/people/check-in')
    def check_in(r:Request,d:dict):
        s=people_actor(r);check(d);location=loc(d)
        with tx() as c:
            if any(x['employee_id']==s['employee_id'] and x['status']=='open' for x in all_of(c,'attendance')):raise Invalid('An open attendance session already exists.')
            row=add(c,'attendance',dict(employee_id=s['employee_id'],start=stamp(),end=None,policy_tracking=True,status='open',in_location=location,out_location=None,elapsed_seconds=None));audit(c,s['email'],'work.check_in',row['id']);return row

    @app.post('/api/people/check-out')
    def check_out(r:Request,d:dict):
        s=people_actor(r);check(d);location=loc(d)
        with tx() as c:
            row=own(c,'attendance',d.get('id'),s['employee_id'])
            if row['status']!='open':raise Invalid('Attendance session is not open.')
            end=stamp()
            for pause in all_of(c,'work_pause'):
                if pause['attendance_id']==row['id'] and not pause['end']:
                    pause['end']=end;save(c,'work_pause',pause);audit(c,s['email'],'work.pause.closed_at_checkout',pause['id'])
            row.update(end=end,status='closed',out_location=location,elapsed_seconds=int((datetime.fromisoformat(end)-datetime.fromisoformat(row['start'])).total_seconds()));save(c,'attendance',row);audit(c,s['email'],'work.check_out',row['id']);return row

    @app.post('/api/work/attendance/close')
    def close_attendance(r:Request,d:dict):
        who=actor(r);check(d)
        with tx() as c:
            row=must(c,'attendance',d.get('id'))
            if row['status']!='open':raise Invalid('Only open sessions can be corrected.')
            end=stamp()
            for pause in all_of(c,'work_pause'):
                if pause['attendance_id']==row['id'] and not pause['end']:
                    pause['end']=end;pause['administratively_closed']=True;save(c,'work_pause',pause);audit(c,who,'work.pause.correct',pause['id'])
            row.update(end=end,status='administratively_closed',elapsed_seconds=None,correction=clean(d.get('reason',''),500));save(c,'attendance',row);audit(c,who,'work.attendance.correct',row['id']);return row

    def submit_time(c,d,e,who):
        import studio
        studio.enforce(c,'timesheet',d)
        dt=actual_date(d.get('date'),now());st=bounds_int(d.get('start_min'),0,1439);end=bounds_int(d.get('end_min'),1,1440);br=bounds_int(d.get('break_minutes',0),0,1439);minutes=end-st-br
        if minutes<=0 or dt<e['start']:raise Invalid('Invalid work interval or employment date.')
        if any(t['employee_id']==e['id'] and t['date']==dt and t['status']!='rejected' and t['start_min']<end and t['end_min']>st for t in all_of(c,'timesheet')):raise Invalid('Overlapping submitted work interval.')
        assignment=None
        if d.get('assignment_id'):
            assignment=own(c,'assignment',d['assignment_id'],e['id'])
            if assignment['status']!='active' or not assignment['start']<=dt<=assignment['end']:raise Invalid('Assignment outside active dates.')
        import workforce
        policy=workforce.current_policy(c,e['id'],dt)
        if assignment and policy and policy['require_task_for_assignment'] and not d.get('task_id'):raise Invalid('An assigned commercial timesheet requires a task under your approved workforce policy.')
        task=None
        if d.get('task_id'):
            import projects
            task,project=projects.task_for_time(c,d['task_id'],e['id'],dt)
            if assignment and assignment['client_id']!=project.get('client_id'):raise Invalid('Task and billing assignment belong to different customers.')
        row=add(c,'timesheet',dict(task_id=task['id'] if task else None,project_id=project['id'] if task else None,employee_id=e['id'],employee_name=e['name'],assignment_id=assignment['id'] if assignment else None,plan_id=assignment['plan_id'] if assignment else None,client_id=assignment['client_id'] if assignment else project.get('client_id') if task else None,client_name=assignment['client_name'] if assignment else project.get('client_name','Internal') if task else 'Internal',date=dt,start_min=st,end_min=end,break_minutes=br,minutes=minutes,billable_minutes=0,report=clean(d.get('report',''),1200),status='submitted',submitted_at=stamp(),invoice_id=None,allocated_cost=None));audit(c,who,'work.timesheet.submit',row['id']);return row

    @app.post('/api/people/timesheets')
    def people_time(r:Request,d:dict):
        s=people_actor(r)
        with tx() as c:
            t=submit_time(c,d,must(c,'employee',s['employee_id']),s['email']);return {'id':t['id'],'status':t['status']}

    @app.post('/api/work/timesheets')
    def admin_time(r:Request,d:dict):
        who=actor(r);check(d)
        with tx() as c:return submit_time(c,d,must(c,'employee',d.get('employee_id')),who)

    @app.post('/api/work/timesheets/{id}/review')
    def review_time(r:Request,id:str,d:dict):
        who=actor(r);check(d);decision=d.get('decision');note=clean(d.get('note',''),600)
        if decision not in ('approved','rejected'):raise Invalid('Invalid review decision.')
        with tx() as c:
            t=must(c,'timesheet',id)
            if t['status']!='submitted':raise Invalid('Only submitted time may be reviewed.')
            minutes=bounds_int(d.get('billable_minutes',0),0,t['minutes']);p=by_id(c,'rate_plan',t['plan_id']) if t['plan_id'] else None
            if minutes and (t.get('historical_import') or decision!='approved' or not p or p['unit']!='hour' or p['status']!='active'):raise Invalid('Only approved hourly work can be billable.')
            cr=by_ref(c,'cost_rate',t['employee_id']+':'+t['date'][:7]);t.update(status=decision,review_note=note,reviewed_at=stamp(),reviewed_by=who,billable_minutes=minutes,allocated_cost=rounded(cr['hourly_cost'],t['minutes']) if cr and decision=='approved' else None,cost_rate_id=cr['id'] if cr else None);save(c,'timesheet',t);audit(c,who,'work.timesheet.'+decision,id);return t

    @app.post('/api/commercial/bill')
    def bill(r:Request,d:dict):
        who=actor(r);check(d);period=clean(d.get('month',''),7);month_date(period,1);due=iso(d.get('due_date'));dt=now()
        if due<dt:raise Invalid('Due date must follow issue date.')
        with tx() as c:
            p=must(c,'rate_plan',d.get('plan_id'));cl=must(c,'client',p['client_id'])
            if p['status']!='active' or cl['status']!='active' or cl.get('migration_hold') or cl['contract_id']!=p['contract_id'] or cl['frequency']!='advanced':raise Invalid('Contract or plan is not active.')
            import controls
            if controls.transition_due(c,cl,dt):raise Invalid('Effective contract transition awaits review; billing paused.')
            if p['unit']=='hour':
                items=[x for x in all_of(c,'timesheet') if x.get('plan_id')==p['id'] and x['status']=='approved' and x['billable_minutes']>0 and x['date'][:7]==period and not x['invoice_id'] and not x.get('historical_import')]
                amount=sum(rounded(p['rate'],x['billable_minutes']) for x in items);minutes=sum(x['billable_minutes'] for x in items);description=f'{p["service_name"]} / {minutes} approved billable minutes / {period}';kind='timesheet'
            else:
                items=[x for x in all_of(c,'milestone') if x['plan_id']==p['id'] and x['status']=='accepted' and not x['invoice_id'] and x['date'][:7]==period];amount=sum(x['amount'] for x in items);description=p['service_name']+' / accepted milestone / '+period;kind='milestone'
            if not items or not amount:raise Invalid('No approved unbilled value in this period.')
            billed=sum(x['base'] for x in all_of(c,'invoice') if x.get('plan_id')==p['id'])
            if billed+amount>p['ceiling']:raise Invalid('Approved contract ceiling exceeded. Review scope and amendment before billing.')
            amounts=calculate(amount,cl['gst_rate'],cl['tds_rate']);ref=a.next_ref(c,'invoice','INV');inv=add(c,'invoice',dict(client_id=cl['id'],client_name=cl['name'],contract_id=cl['contract_id'],contract_sha=cl['contract_sha'],period=period,issue_date=dt,due_date=due,description=description,status='draft',received=0,confirmed_tds=0,balance=amounts['gross'],expected_balance=amounts['expected_net'],deferred=False,pdf_id=None,plan_id=p['id'],source_ids=[x['id'] for x in items],source_kind=kind,**amounts),ref)
            for item in items:item['invoice_id']=inv['id'];save(c,kind,item)
            audit(c,who,'commercial.bill.draft',inv['id']);return inv

    @app.post('/api/vendors')
    def vendor(r:Request,d:dict):
        who=actor(r);check(d);name=clean(d.get('name',''),160);ref=clean(d.get('reference',''),80).casefold()
        with tx() as c:
            unique(c,'vendor',ref);row=add(c,'vendor',dict(name=name,email=email(d.get('email','')),legal_reference=clean(d.get('legal_reference',''),300),status='active'),ref);audit(c,who,'vendor.create',row['id']);return row

    @app.post('/api/payables/bills')
    def payable(r:Request,d:dict):
        who=actor(r);check(d);dt=actual_date(d.get('date'),now());due=iso(d.get('due_date'));amount=money(d.get('amount'));ref=clean(d.get('reference',''),100)
        if due<dt or not amount:raise Invalid('Positive bill and valid due date required.')
        if d.get('tax_treatment')!='verified_no_gst_tds':raise Invalid('Only reviewed bills with no GST or TDS are qualified in this release.')
        with tx() as c:
            v=must(c,'vendor',d.get('vendor_id'));key=v['id']+':'+ref.casefold();unique(c,'vendor_bill',key);row=add(c,'vendor_bill',dict(vendor_id=v['id'],vendor_name=v['name'],reference=ref,date=dt,due_date=due,amount=amount,balance=amount,description=clean(d.get('description',''),500),evidence=clean(d.get('evidence',''),800),tax_treatment=d['tax_treatment'],status='open'),key);books.post(c,'vendor_bill','vendor_bill:'+row['id'],dt,[books.line('5200',amount),books.line('2100',credit=amount,party=v['id'])],who,'Reviewed vendor bill '+ref);audit(c,who,'payable.bill',row['id']);return row

    @app.post('/api/payables/payments')
    def payable_payment(r:Request,d:dict):
        who=actor(r);check(d);dt=actual_date(d.get('date'),now());amount=money(d.get('amount'));ref=clean(d.get('reference',''),150)
        with tx() as c:
            b=must(c,'vendor_bill',d.get('bill_id'))
            if dt<b['date'] or amount<=0 or amount>b['balance']:raise Invalid('Payment exceeds open payable or predates bill.')
            unique(c,'vendor_payment',ref.casefold());row=add(c,'vendor_payment',dict(bill_id=b['id'],vendor_id=b['vendor_id'],amount=amount,date=dt,reference=ref,evidence=clean(d.get('evidence',''),500)),ref.casefold());books.post(c,'vendor_payment','vendor_payment:'+row['id'],dt,[books.line('2100',amount,party=b['vendor_id']),books.line('1120',credit=amount)],who,'Confirmed vendor disbursement '+ref);b['balance']-=amount;b['status']='paid' if not b['balance'] else 'partial';save(c,'vendor_bill',b);audit(c,who,'payable.payment',row['id']);return row

    @app.post('/api/planning/forecasts')
    def create_forecast(r:Request,d:dict):
        who=actor(r);check(d);asof=actual_date(d.get('as_of'),now());reserve=money(d.get('reserve'));weeks=d.get('weeks');down=rate(d.get('downside_collection_pct'));up=bounds_int(d.get('upside_collection_pct'),100,200)*100;cost=bounds_int(d.get('downside_operating_cost_pct'),100,200)*100
        if not isinstance(weeks,list) or len(weeks)!=13 or any(not isinstance(x,dict) for x in weeks):raise Invalid('Supply exactly 13 weekly assumptions.')
        weekly=[]
        for i,w in enumerate(weeks):
            weekly.append(dict(week=(date.fromisoformat(asof)+timedelta(days=1+7*i)).isoformat(),**{k:money(w.get(k)) for k in ['collections','other_in','operating_out','tax_out','financing_out']},basis=clean(w.get('basis',''),500)))
        with tx() as c:
            b=books.statements(c,asof[:7]+'-01',asof);opening=b['cash_flow']['closing'];data=dict(as_of=asof,opening_cash=opening,unmapped=b['cash_flow']['unmapped'],reserve=reserve,weekly=weekly,downside_collection_bps=down,upside_collection_bps=up,downside_cost_bps=cost,scenarios=forecast_model(opening,weekly,reserve,down,up,cost),basis=clean(d.get('basis',''),800),status='provisional',approved_by=who);sha=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest();prior=by_ref(c,'forecast',sha)
            if prior:return prior
            row=add(c,'forecast',data,sha);audit(c,who,'planning.forecast',row['id']);return row

    @app.get('/api/operations')
    def operations_state(r:Request):
        actor(r)
        with tx() as c:return {k:all_of(c,k) for k in ['service','rate_plan','milestone','assignment','cost_rate','timesheet','attendance','vendor','vendor_bill','vendor_payment','forecast']}

    @app.get('/api/portal/work')
    def customer_work(r:Request):
        s=a.portal_actor(r);id=s['client_id']
        with tx() as c:
            plans=[x for x in all_of(c,'rate_plan') if x['client_id']==id];times=[x for x in all_of(c,'timesheet') if x.get('client_id')==id and x['status']=='approved'];milestones=[x for x in all_of(c,'milestone') if x['client_id']==id and x['status']=='accepted'];return {'services':[dict(name=p['service_name'],label=p['label'],unit=p['unit'],rate=p['rate'],ceiling=p['ceiling'],start=p['start'],end=p['end'],approved_minutes=sum(t['billable_minutes'] for t in times if t['plan_id']==p['id']),draft_or_issued_minutes=sum(t['billable_minutes'] for t in times if t['plan_id']==p['id'] and t['invoice_id'])) for p in plans],'work':[dict(date=t['date'],minutes=t['billable_minutes'],service='Historical work (not newly billable)' if t.get('historical_import') else next((p['service_name'] for p in plans if p['id']==t['plan_id']),'Service')) for t in times if t['billable_minutes']>0],'milestones':[dict(date=x['date'],description=x['description'],amount=x['amount']) for x in milestones]}
