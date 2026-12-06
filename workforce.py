"""R07: versioned workforce policies and deterministic, advisory exceptions.
No payroll mutations, location trails, or implicit working-time inference.
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import os, csv, io
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse, Response
from engine import Invalid, clean, iso, bounds_int
from store import tx, all_of, by_id, by_ref, add, save, audit

RULES=('attendance_reminders','task_reminders','daily_reports','weekly_reports','monthly_reports','email_enabled','require_task_for_assignment')

def clock(): return datetime.now(timezone.utc)
def zone(): return ZoneInfo(os.getenv('TZ_NAME','Asia/Kolkata'))
def day_now(): return clock().astimezone(zone()).date()
def confirmed(d):
    if d.get('confirm') is not True: raise Invalid('Explicit approval is required.')
def stamp(): return clock().isoformat()
def date_range(start,end):
    if end<start or (end-start).days>92: raise Invalid('Use a valid report range of at most 93 days.')
    return [start+timedelta(days=i) for i in range((end-start).days+1)]
def select_policy(policies,eid,dt):
    eligible=[p for p in policies if p['effective']<=dt.isoformat() and p['employee_id'] in ('',eid)]
    specific=[p for p in eligible if p['employee_id']==eid]
    return max(specific or eligible,key=lambda p:p['effective'],default=None)
def current_policy(c,eid,dt):
    import hrms
    return hrms.schedule(all_of(c,'work_policy'),all_of(c,'hr_roster'),eid,date.fromisoformat(dt))
def wall(dt,minute):return datetime.combine(dt,time.min,tzinfo=zone())+timedelta(minutes=minute)
def parse(s):return datetime.fromisoformat(s).astimezone(zone())
def mins(delta):return max(0,int(delta.total_seconds()//60))

def create_policy(c,d,actor,today):
    confirmed(d);eid=d.get('employee_id') or '';effective=iso(d.get('effective'))
    if effective<today.isoformat():raise Invalid('Policies cannot be backdated.')
    if eid and not by_id(c,'employee',eid):raise Invalid('Unknown employee.')
    if any(l['status']=='approved' and 'charged_units' in l and (not eid or l['employee_id']==eid) and l['end']>=effective for l in all_of(c,'work_leave')):raise Invalid('Resolve affected approved managed leave before changing its base schedule.')
    workdays=d.get('workdays');
    if not isinstance(workdays,list) or not workdays or any(type(x)!=int or x<0 or x>6 for x in workdays) or len(set(workdays))!=len(workdays):raise Invalid('Choose unique workdays (Monday=0).')
    st=bounds_int(d.get('start_min'),0,1439);en=bounds_int(d.get('end_min'),1,1440)
    if en<=st:raise Invalid('Same-day shift end must follow start; overnight shifts require review.')
    br=bounds_int(d.get('break_allowance'),0,en-st-1);target=bounds_int(d.get('daily_minutes'),1,en-st)
    if target>en-st-br:raise Invalid('Daily target cannot exceed shift less the permitted unpaid break.')
    rules={}
    for name in RULES:
        if type(d.get(name))!=bool:raise Invalid('Explicit required/optional rule selections: '+name)
        rules[name]=d[name]
    max_pauses=bounds_int(d.get('max_pauses',0),0,50);escalate_after=bounds_int(d.get('escalate_after',0),0,7)
    grace=bounds_int(d.get('grace'),0,120);lead=bounds_int(d.get('task_lead_days'),0,14);notify=bounds_int(d.get('reminder_min'),0,1439)
    ref=(eid or 'organisation')+':'+effective
    if by_ref(c,'work_policy',ref):raise Invalid('This scope already has a policy for that effective date. Use a later date; policy history is immutable.')
    row=add(c,'work_policy',dict(employee_id=eid,effective=effective,workdays=sorted(workdays),start_min=st,end_min=en,break_allowance=br,daily_minutes=target,weekly_minutes=target*len(workdays),grace=grace,task_lead_days=lead,reminder_min=notify,max_pauses=max_pauses,escalate_after=escalate_after,**rules,basis=clean(d.get('basis',''),600),approved_by=actor),ref);audit(c,actor,'work.policy.approve',row['id']);return row

def daily(e,dt,policies,holidays,leaves,sessions,pauses,timesheets,now,rosters=(),corrections=()):
    import hrms
    key=dt.isoformat();p,scheduled_minutes,planned_state=hrms.plan_day(e,dt,policies,rosters,holidays,leaves);base=dict(employee_id=e['id'],name=e['name'],date=key,policy_id=p['id'] if p else None,scheduled_minutes=0,net_presence_minutes=None,elapsed_minutes=0,break_minutes=None,pause_count=None,submitted_minutes=0,approved_minutes=0,billable_minutes=0,exceptions=[],state='unconfigured',first_in=None,last_out=None)
    for t in timesheets:
        if t['employee_id']==e['id'] and t['date']==key and t['status']!='rejected':
            base['submitted_minutes']+=t['minutes']
            if t['status']=='approved':base['approved_minutes']+=t['minutes'];base['billable_minutes']+=t['billable_minutes']
    if planned_state=='not_employed':base['state']='not_employed';return base
    if not p:return base
    scheduled=bool(scheduled_minutes);base['scheduled_minutes']=scheduled_minutes
    base['roster_id']=p.get('roster_id');base['leave_portion']=planned_state if planned_state=='partial_leave' else None
    shift_start=wall(dt,p['start_min']);shift_end=wall(dt,p['end_min']);localnow=now.astimezone(zone());day_start=wall(dt,0);day_end=wall(dt,1440)
    relevant=[];uncertain=False;open_session=False;elapsed_seconds=0;break_seconds=0;pause_count=0
    for s in sessions:
        if s['employee_id']!=e['id']:continue
        st=parse(s['start']);en=parse(s['end']) if s.get('end') else localnow
        if st>=day_end or en<=day_start:continue
        relevant.append(s);elapsed_seconds+=max(0,(min(en,day_end)-max(st,day_start)).total_seconds())
        if s['status']=='open':open_session=True
        if s['status'] not in ('closed','open') or not s.get('policy_tracking') or st<day_start or en>day_end:uncertain=True
        for pause in pauses:
            if pause['attendance_id']!=s['id']:continue
            ps=parse(pause['start']);pe=parse(pause['end']) if pause.get('end') else localnow
            if pe>day_start and ps<day_end:
                break_seconds+=max(0,(min(pe,day_end,en)-max(ps,day_start,st)).total_seconds());pause_count+=1
    correction,stale=hrms.reviewed_correction(e['id'],dt,sessions,pauses,corrections)
    if correction:
        base['correction_id']=correction['id'];base['correction_stale']=stale
        if stale:base['exceptions'].append('attendance_correction_stale');uncertain=True
        else:
            uncertain=False;open_session=False;elapsed_seconds=break_seconds=pause_count=0;relevant=[]
            if correction['present']:
                relevant=[dict(start=wall(dt,correction['start_min']).isoformat(),end=wall(dt,correction['end_min']).isoformat())]
                elapsed_seconds=(correction['end_min']-correction['start_min'])*60;break_seconds=correction['break_minutes']*60;pause_count=correction['pause_count']
    elapsed=int(elapsed_seconds//60);breaks=int(break_seconds//60)
    base['elapsed_minutes']=elapsed
    if relevant:
        base['first_in']=min((s['start'] for s in relevant),key=parse);base['last_out']=None if open_session else max((s['end'] for s in relevant),key=parse)
        if not uncertain:base['break_minutes']=breaks;base['pause_count']=pause_count;base['net_presence_minutes']=max(0,int((elapsed_seconds-break_seconds)//60))
    else:base['break_minutes']=0;base['pause_count']=0;base['net_presence_minutes']=None if uncertain else 0
    ex=base['exceptions'];past_end=localnow>=shift_end+timedelta(minutes=p['grace'])
    if not scheduled:
        base['state']=planned_state
        if relevant:ex.append('unscheduled_attendance_review')
        return base
    base['state']='in_progress' if not past_end else 'review' if uncertain or open_session else 'assessed'
    if not relevant:
        if localnow>shift_start+timedelta(minutes=p['grace']):ex.append('missing_check_in' if not past_end else 'absence_review')
        if not past_end:base['net_presence_minutes']=None
        return base
    if parse(base['first_in'])>shift_start+timedelta(minutes=p['grace']):ex.append('late_check_in')
    if uncertain:ex.append('attendance_evidence_incomplete')
    if open_session and past_end:ex.append('missing_check_out')
    if not open_session and past_end and parse(base['last_out'])<shift_end-timedelta(minutes=p['grace']):ex.append('early_check_out')
    if not uncertain and break_seconds>p['break_allowance']*60:ex.append('excess_break')
    if not uncertain and p.get('max_pauses',0) and pause_count>p['max_pauses']:ex.append('excess_pause_count')
    if past_end and not open_session and not uncertain and base['net_presence_minutes']<p['daily_minutes']:ex.append('daily_presence_shortfall')
    if past_end and base['submitted_minutes']<p['daily_minutes']:ex.append('timesheet_gap_review')
    if open_session or uncertain:base['net_presence_minutes']=None
    return base

def report(c,start,end,now,employee_id=''):
    days=date_range(start,end);policies=all_of(c,'work_policy');holidays=all_of(c,'work_holiday');leaves=all_of(c,'work_leave');sessions=all_of(c,'attendance');pauses=all_of(c,'work_pause');times=all_of(c,'timesheet');rosters=all_of(c,'hr_roster');corrections=all_of(c,'hr_correction')
    employees=[e for e in all_of(c,'employee') if (e['status']=='active' or e.get('employment_end','')>=start.isoformat()) and e['start']<=end.isoformat() and (not employee_id or e['id']==employee_id)]
    rows=[daily(e,d,policies,holidays,leaves,sessions,pauses,times,now,rosters,corrections) for e in employees for d in days if d.isoformat()>=e['start'] and (not e.get('employment_end') or d.isoformat()<=e['employment_end'])]
    summaries=[]
    for e in employees:
        rr=[r for r in rows if r['employee_id']==e['id']];scheduled=sum(r['scheduled_minutes'] for r in rr);known=sum(r['net_presence_minutes'] or 0 for r in rr if r['scheduled_minutes']);unknown=sum(r['net_presence_minutes'] is None for r in rr if r['scheduled_minutes']);unconfigured=sum(r['state']=='unconfigured' for r in rr);complete=not unknown and not unconfigured and end<now.astimezone(zone()).date();shortfall=max(0,scheduled-known) if complete else None
        summaries.append(dict(employee_id=e['id'],name=e['name'],scheduled_minutes=scheduled,known_presence_minutes=known,unknown_days=unknown,unconfigured_days=unconfigured,submitted_minutes=sum(r['submitted_minutes'] for r in rr),approved_minutes=sum(r['approved_minutes'] for r in rr),billable_minutes=sum(r['billable_minutes'] for r in rr),presence_shortfall_minutes=shortfall,submitted_shortfall_minutes=max(0,scheduled-sum(r['submitted_minutes'] for r in rr)) if complete else None,approved_shortfall_minutes=max(0,scheduled-sum(r['approved_minutes'] for r in rr)) if complete else None,complete=complete,exception_count=sum(len(r['exceptions']) for r in rr)))
    return dict(start=start.isoformat(),end=end.isoformat(),timezone=str(zone()),as_of=now.isoformat(),employees=summaries,days=rows,notice='Attendance presence is not verified productive work or billable hours. Historical sessions without break evidence remain unknown. Advisory exceptions never deduct salary or change accounting.')

def reminder(c,a,key,e,kind,message,p,day):
    if by_ref(c,'work_notice',key):return 0
    row=add(c,'work_notice',dict(employee_id=e['id'],date=day,kind=kind,message=message,policy_id=p['id'],status='available'),key)
    live_policy=current_policy(c,e['id'],day)
    if p['email_enabled'] and live_policy and live_policy['email_enabled'] and e.get('people_enabled') and kind!='manager_review':a.queue(c,'work:'+key,e['email'],'Hue Cycle / '+kind.replace('_',' ').title(),message+' Review your private workspace. No payroll decision has been made.')
    audit(c,'workforce.scheduler','work.notice',row['id']);return 1

def run(c,a,now=None):
    """Idempotent daily/weekly/monthly rule evaluation, independent of email delivery."""
    import hrms
    now=now or clock();local=now.astimezone(zone());dt=local.date();key=dt.isoformat();policies=all_of(c,'work_policy');employees=[e for e in all_of(c,'employee') if e['status']=='active' and e['start']<=key];tasks=all_of(c,'task');projects={p['id']:p for p in all_of(c,'project')};count=0
    if not policies:return {'notices':0,'reports':0}
    today_report=report(c,dt,dt,now);daily_by={r['employee_id']:r for r in today_report['days']};reports=0
    for e in employees:
        p=hrms.schedule(policies,all_of(c,'hr_roster'),e['id'],dt)
        if not p:continue
        if p['attendance_reminders']:
            r=daily_by[e['id']]
            for exception in r['exceptions']:
                count+=reminder(c,a,'attendance:'+e['id']+':'+key+':'+exception,e,exception,'Attendance review for '+key+': '+exception.replace('_',' ')+'.',p,key)
        if p['task_reminders'] and local.hour*60+local.minute>=p['reminder_min'] and daily_by[e['id']]['scheduled_minutes']:
            due=[t for t in tasks if t.get('employee_id')==e['id'] and t['status'] not in ('done','cancelled','review') and projects.get(t['project_id'],{}).get('status')=='active' and date.fromisoformat(t['due'])<=dt+timedelta(days=p['task_lead_days'])]
            if due:count+=reminder(c,a,'tasks:'+e['id']+':'+key,e,'task_digest',f'{len(due)} assigned task(s) due soon or overdue. Review your project workspace.',p,key)
        if p.get('escalate_after',0) and p['attendance_reminders'] and daily_by[e['id']]['exceptions']:
            week_start=dt-timedelta(days=dt.weekday());w=report(c,week_start,dt,now,e['id']);flagged=sum(bool(r['exceptions']) for r in w['days'] if r['scheduled_minutes'])
            if flagged>=p['escalate_after']:
                escalation_key='manager-review:'+e['id']+':'+week_start.isoformat();count+=reminder(c,a,escalation_key,e,'manager_review',f'{flagged} scheduled day(s) have attendance or timesheet exceptions this week. Management should review evidence and discuss any corrections. No deduction applied.',p,key)
                if p['email_enabled']:a.alert(c,'work:'+escalation_key,'Workforce review requested',e['name']+' has repeated policy exceptions; review the private workforce workspace. No disciplinary action has been taken.')
        week_start=dt-timedelta(days=dt.weekday());week_days=[week_start+timedelta(days=i) for i in range(7)]
        holidays=all_of(c,'work_holiday');approved_leave=all_of(c,'work_leave');rosters=all_of(c,'hr_roster')
        planned=[d for d in week_days if hrms.plan_day(e,d,policies,rosters,holidays,approved_leave)[1]]
        if p['weekly_reports'] and planned and dt==planned[-1] and local.hour*60+local.minute>=p['reminder_min']:
            w=report(c,dt-timedelta(days=dt.weekday()),dt,now,e['id'])['employees'][0]
            count+=reminder(c,a,'weekly-progress:'+e['id']+':'+key,e,'weekly_progress',f"Weekly review: {w['scheduled_minutes']} scheduled minutes; {w['submitted_minutes']} submitted, {w['approved_minutes']} approved. Review gaps and outstanding timesheets before the week ends.",p,key)
    monday=dt-timedelta(days=dt.weekday());last_week=monday-timedelta(days=7);last_month_end=dt.replace(day=1)-timedelta(days=1);yesterday=dt-timedelta(days=1);periods=[('daily',yesterday,yesterday),('weekly',last_week,monday-timedelta(days=1)),('monthly',last_month_end.replace(day=1),last_month_end)]
    for kind,start,end in periods:
        eligible=[e for e in employees if (p:=select_policy(policies,e['id'],end)) and p[kind+'_reports'] and e['start']<=end.isoformat()]
        if not eligible:continue
        ref=kind+':'+end.isoformat()
        if not by_ref(c,'work_report',ref):
            data=report(c,start,end,now)
            if kind=='daily':
                relevant={r['employee_id'] for r in data['days'] if r['scheduled_minutes'] or r['elapsed_minutes'] or r['submitted_minutes']}
                eligible=[e for e in eligible if e['id'] in relevant]
                if not eligible:continue
            ids={e['id'] for e in eligible};data['employees']=[x for x in data['employees'] if x['employee_id'] in ids];data['days']=[x for x in data['days'] if x['employee_id'] in ids];snap=add(c,'work_report',dict(kind=kind,period_end=end.isoformat(),data=data),ref);audit(c,'workforce.scheduler','work.report.snapshot',snap['id']);reports+=1
            for e in eligible:
                p=select_policy(policies,e['id'],end);summary=next((x for x in data['employees'] if x['employee_id']==e['id']),None)
                if summary:
                    msg=f'{kind.title()} attendance and work report ready for {start} to {end}. '
                    msg+=('Presence shortfall: '+str(summary['presence_shortfall_minutes'])+' minutes.' if summary['complete'] else 'Incomplete attendance or policy evidence; review required.')
                    count+=reminder(c,a,ref+':'+e['id'],e,kind+'_report',msg,p,key)
            if any(select_policy(policies,e['id'],end)['email_enabled'] and (current:=select_policy(policies,e['id'],dt)) and current['email_enabled'] for e in eligible):a.alert(c,'work:'+ref,'Workforce '+kind+' report ready','Review the immutable workforce snapshot and outstanding exceptions in Workforce policy. No deductions applied.')
    return {'notices':count,'reports':reports}

def allow_queued_mail(c,row,a):
    ref=row['ref'];day=day_now().isoformat()
    if not (ref.startswith('work:') or ref.startswith('alert:work:')):return True
    if os.getenv('WORKFORCE_AUTOMATION_ENABLED')!='1':return False
    admin=ref.startswith('alert:work:');key=ref[len('alert:work:'):] if admin else ref[len('work:'):];notice=by_ref(c,'work_notice',key)
    def eligible(eid,require_access=True):
        employee=by_id(c,'employee',eid);p=current_policy(c,eid,day)
        return bool(employee and employee['status']=='active' and p and p['email_enabled'] and (not require_access or employee.get('people_enabled')))
    if not admin:
        if not notice or not eligible(notice['employee_id']):return False
        return row['to']==by_id(c,'employee',notice['employee_id'])['email']
    if row['to']!=os.getenv('ALERT_EMAIL',a.ADMIN):return False
    if notice:return eligible(notice['employee_id'],False)
    snap=by_ref(c,'work_report',key)
    return bool(snap and any(eligible(e['employee_id'],False) for e in snap['data']['employees']))

def install(a):
    app=a.app
    def actor(r):return a.get_actor(r)['email']
    @app.get('/workforce',response_class=HTMLResponse)
    def page(r:Request):
        actor(r);return HTMLResponse((a.ROOT/'static/workforce.html').read_text())
    @app.get('/workforce.js')
    def script(r:Request):
        actor(r);return Response((a.ROOT/'static/workforce.js').read_text(),media_type='application/javascript')
    @app.get('/api/workforce')
    def state(r:Request):
        actor(r)
        with tx() as c:return dict(today=day_now().isoformat(),employees=[{k:e[k] for k in ('id','name','start','status')} for e in all_of(c,'employee')],policies=all_of(c,'work_policy'),holidays=all_of(c,'work_holiday'),leaves=all_of(c,'work_leave'),notices=all_of(c,'work_notice')[-300:],reports=[{k:v for k,v in x.items() if k!='data'} for x in all_of(c,'work_report')],automation_enabled=os.getenv('WORKFORCE_AUTOMATION_ENABLED')=='1',scheduler_enabled=os.getenv('SCHEDULER_ENABLED')=='1',mail_enabled=os.getenv('AUTOMATION_ENABLED')=='1')
    @app.post('/api/workforce/policies')
    def policy(r:Request,d:dict):
        who=actor(r)
        with tx() as c:return create_policy(c,d,who,day_now())
    @app.post('/api/workforce/holidays')
    def holiday(r:Request,d:dict):
        who=actor(r);confirmed(d);dt=iso(d.get('date'));label=clean(d.get('name',''),120)
        with tx() as c:
            if by_ref(c,'work_holiday',dt):raise Invalid('Holiday already recorded.')
            if any(l['status']=='approved' and dt in l.get('charged_dates',[]) for l in all_of(c,'work_leave')):raise Invalid('Resolve managed leave before changing the charged workday into a holiday.')
            row=add(c,'work_holiday',dict(date=dt,name=label),dt);audit(c,who,'work.holiday.approve',row['id']);return row
    def leave_new(c,eid,d,who):
        import hrms
        e=a.must(c,'employee',eid);facts=hrms.leave_facts(c,e,d);start,end=iso(d.get('start')),iso(d.get('end'))
        row=add(c,'work_leave',dict(employee_id=eid,start=start,end=end,reason=clean(d.get('reason',''),400),status='requested',prepared_by=who,**facts));audit(c,who,'work.leave.request',row['id']);return row
    @app.post('/api/workforce/leave')
    def admin_leave(r:Request,d:dict):
        who=actor(r)
        with tx() as c:return leave_new(c,d.get('employee_id'),d,who)
    @app.post('/api/people/leave')
    def employee_leave(r:Request,d:dict):
        s=a.people_actor(r)
        with tx() as c:return leave_new(c,s['employee_id'],d,s['email'])
    @app.post('/api/workforce/leave/{id}/review')
    def review_leave(r:Request,id:str,d:dict):
        who=actor(r);confirmed(d);status=d.get('decision');note=clean(d.get('note',''),400)
        if status not in ('approved','rejected','cancelled'):raise Invalid('Invalid leave decision.')
        with tx() as c:
            row=a.must(c,'work_leave',id)
            if row['status']!='requested' and not (row['status']=='approved' and status=='cancelled'):raise Invalid('Leave decision already recorded.')
            if 'charged_units' in row:
                import hrms
                if who==row['prepared_by']:raise HTTPException(403,'Independent leave review required.')
                if status=='approved':
                    facts=hrms.leave_facts(c,a.must(c,'employee',row['employee_id']),row,ignore_id=id)
                    if any(row.get(k)!=v for k,v in facts.items()):raise Invalid('Schedule or charge changed; reject and submit again.')
                if status=='cancelled' and row['status']=='approved' and row['start']<=day_now().isoformat():raise Invalid('Historical managed leave cannot be cancelled retrospectively.')
            else:
                # A pending unmanaged request cannot bypass a subsequently approved entitlement bank.
                if status=='approved':
                    import hrms
                    hrms.leave_facts(c,a.must(c,'employee',row['employee_id']),row,ignore_id=id)
            row.update(status=status,review_note=note,reviewed_by=who,reviewed_at=stamp());save(c,'work_leave',row);audit(c,who,'work.leave.'+status,id);return row
    @app.post('/api/people/pause')
    def pause(r:Request,d:dict):
        s=a.people_actor(r);confirmed(d);action=d.get('action')
        if action not in ('pause','resume'):raise Invalid('Invalid pause action.')
        with tx() as c:
            session=by_id(c,'attendance',d.get('attendance_id'))
            if not session or session['employee_id']!=s['employee_id'] or session['status']!='open':raise HTTPException(404,'Open session not found.')
            active=next((x for x in all_of(c,'work_pause') if x['attendance_id']==session['id'] and not x['end']),None)
            if action=='pause':
                if active:raise Invalid('Already paused.')
                row=add(c,'work_pause',dict(employee_id=s['employee_id'],attendance_id=session['id'],start=stamp(),end=None))
            else:
                if not active:raise Invalid('No open pause.')
                active['end']=stamp();row=save(c,'work_pause',active)
            audit(c,s['email'],'work.'+action,row['id']);return row
    @app.get('/api/people/policy')
    def own_policy(r:Request):
        s=a.people_actor(r);dt=day_now();eid=s['employee_id']
        with tx() as c:
            p=current_policy(c,eid,dt.isoformat());personal_reports=[{'id':x['id'],'kind':x['kind'],'period_end':x['period_end'],'summary':row} for x in all_of(c,'work_report') for row in x['data']['employees'] if row['employee_id']==eid];return dict(reports=personal_reports,policy={k:v for k,v in p.items() if k not in ('approved_by','basis')} if p else None,week=report(c,dt-timedelta(days=dt.weekday()),dt,clock(),eid),pauses=[x for x in all_of(c,'work_pause') if x['employee_id']==eid],leave=[x for x in all_of(c,'work_leave') if x['employee_id']==eid],notices=[{k:x[k] for k in ('id','date','kind','message','status')} for x in all_of(c,'work_notice') if x['employee_id']==eid][-30:])
    @app.post('/api/workforce/notices/{id}/acknowledge')
    def acknowledge(r:Request,id:str,d:dict):
        who=actor(r);confirmed(d);note=clean(d.get('note',''),400)
        with tx() as c:
            row=a.must(c,'work_notice',id)
            if row['status']!='available':raise Invalid('Already reviewed.')
            row.update(status='reviewed',review_note=note,reviewed_by=who,reviewed_at=stamp());save(c,'work_notice',row);audit(c,who,'work.notice.review',id);return {'status':'reviewed'}
    @app.get('/api/people/policy/reports/{id}')
    def personal_snapshot(r:Request,id:str):
        s=a.people_actor(r)
        with tx() as c:
            row=a.must(c,'work_report',id);eid=s['employee_id'];data=row['data'];own=[x for x in data['employees'] if x['employee_id']==eid]
            if not own:raise HTTPException(404,'Report not found.')
            return dict(kind=row['kind'],period_end=row['period_end'],data={**data,'employees':own,'days':[x for x in data['days'] if x['employee_id']==eid]})
    @app.get('/api/workforce/report')
    def live_report(r:Request,start:str,end:str,employee_id:str=''):
        actor(r)
        if date.fromisoformat(iso(end))>day_now():raise Invalid('Attendance reports cannot include future dates.')
        if employee_id:
            with tx() as c:a.must(c,'employee',employee_id)
        with tx() as c:return report(c,date.fromisoformat(iso(start)),date.fromisoformat(iso(end)),clock(),employee_id)
    def report_csv(data):
        buf=io.StringIO();w=csv.writer(buf);cols=['name','date','state','scheduled_minutes','elapsed_minutes','break_minutes','pause_count','net_presence_minutes','submitted_minutes','approved_minutes','billable_minutes','exceptions'];w.writerow(cols)
        for row in data['days']:
            vals=[', '.join(row[k]) if isinstance(row[k],list) else row[k] for k in cols];w.writerow([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for v in vals])
        return Response(buf.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="workforce-review.csv"'})
    @app.get('/api/workforce/report.csv')
    def export(r:Request,start:str,end:str,employee_id:str=''):
        return report_csv(live_report(r,start,end,employee_id))
    @app.get('/api/workforce/reports/{id}/csv')
    def saved_csv(r:Request,id:str):
        actor(r)
        with tx() as c:return report_csv(a.must(c,'work_report',id)['data'])
    @app.get('/api/people/policy/reports/{id}/csv')
    def personal_csv(r:Request,id:str):return report_csv(personal_snapshot(r,id)['data'])
    @app.get('/api/workforce/reports/{id}')
    def saved(r:Request,id:str):
        actor(r)
        with tx() as c:return a.must(c,'work_report',id)
    @app.post('/api/workforce/run')
    def evaluate(r:Request,d:dict):
        actor(r);confirmed(d)
        # Manual explicit run creates internal notifications and, if policy permits, queued email.
        with tx() as c:return run(c,a)
