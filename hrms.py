"""Reviewed workforce scheduling, entitlement and attendance correction.
Management-policy scope only: no automatic statutory entitlements or payroll effects.
Original attendance and immutable historical report snapshots are never overwritten.
"""
from datetime import date, timedelta, datetime, timezone
import hashlib, json
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse, Response
from engine import Invalid, clean, iso, bounds_int
from store import tx, all_of, by_id, add, save, audit
import workforce

CATEGORIES=('annual','sick','personal','compensatory','unpaid')
PORTIONS=('full','first_half','second_half')

def confirm(d):
    if d.get('confirm') is not True:raise Invalid('Explicit confirmation required.')
def employed(e,day):return e['start']<=day and (e['status']=='active' or bool(e.get('employment_end') and day<=e['employment_end']))
def approved_for(rows,eid,day):
    return next((x for x in reversed(rows) if x['employee_id']==eid and x['date']==day and x['status']=='approved'),None)
def schedule(policies,rosters,eid,dt):
    p=workforce.select_policy(policies,eid,dt)
    if not p:return None
    r=approved_for(rosters,eid,dt.isoformat())
    if not r:return p
    # An explicitly reviewed dated roster overrides only the work window, not notification or payroll rules.
    return {**p,'workdays':[dt.weekday()] if r['working'] else [],'start_min':r['start_min'],'end_min':r['end_min'],'daily_minutes':r['daily_minutes'],'break_allowance':r['break_allowance'],'roster_id':r['id']}
def leave_on(leaves,eid,day):
    for l in leaves:
        if l['employee_id']!=eid or l['status']!='approved' or not l['start']<=day<=l['end']:continue
        if 'charged_dates' not in l or day in l['charged_dates']:return l
    return None

def remaining_shift(p,l):
    if not l or l.get('portion','full')=='full':return p
    # Approved half-day removes the specified half of the scheduled window. Split target/break
    # by proportional window minutes; exact totals across both halves are conserved.
    span=p['end_min']-p['start_min'];left=span//2;mid=p['start_min']+left
    target_left=max(1,min(p['daily_minutes']-1,p['daily_minutes']*left//span));break_left=max(0,p['daily_minutes']+p['break_allowance']-target_left-(span-left),min(p['break_allowance']*left//span,left-target_left))
    if l['portion']=='first_half':
        return {**p,'start_min':mid,'daily_minutes':p['daily_minutes']-target_left,'break_allowance':p['break_allowance']-break_left}
    return {**p,'end_min':mid,'daily_minutes':target_left,'break_allowance':break_left}

def plan_day(e,dt,policies,rosters,holidays,leaves):
    day=dt.isoformat();p=schedule(policies,rosters,e['id'],dt)
    if not employed(e,day):return p,0,'not_employed'
    if p is None:return None,None,'unconfigured'
    if any(x['date']==day for x in holidays):return p,0,'holiday'
    if dt.weekday() not in p['workdays']:return p,0,'non_workday'
    l=leave_on(leaves,e['id'],day)
    if l and l.get('portion','full')=='full':return p,0,'approved_leave'
    if l:p=remaining_shift(p,l)
    return p,p['daily_minutes'],'partial_leave' if l else 'scheduled'

def balances(c,eid,year):
    grants=[x for x in all_of(c,'hr_leave_grant') if x['employee_id']==eid and x['year']==year and x['status']=='approved']
    leaves=[x for x in all_of(c,'work_leave') if x['employee_id']==eid and x.get('year')==year and x['status'] in ('requested','approved') and x.get('category') in CATEGORIES]
    out=[]
    for cat in CATEGORIES:
        g=sum(x['units'] for x in grants if x['category']==cat)
        pending=sum(x['charged_units'] for x in leaves if x['category']==cat and x['status']=='requested');used=sum(x['charged_units'] for x in leaves if x['category']==cat and x['status']=='approved')
        if g or pending or used or cat=='unpaid':out.append(dict(category=cat,granted_units=g,approved_units=used,reserved_units=pending,available_units=None if cat=='unpaid' else g-used-pending))
    return out

def leave_facts(c,e,d,ignore_id=None):
    start,end=iso(d.get('start')),iso(d.get('end'));days=workforce.date_range(date.fromisoformat(start),date.fromisoformat(end))
    if not employed(e,start) or not employed(e,end) or e['status']!='active':raise Invalid('Leave outside active employment.')
    if any(x['id']!=ignore_id and x['employee_id']==e['id'] and x['status'] in ('requested','approved') and x['start']<=end and x['end']>=start for x in all_of(c,'work_leave')):raise Invalid('Overlapping leave request.')
    cat=d.get('category');portion=d.get('portion','full')
    grants=all_of(c,'hr_leave_grant');years={x.year for x in days}
    if cat is None and portion=='full':
        if any(x['employee_id']==e['id'] and x['status']=='approved' and x['year'] in years for x in grants):raise Invalid('A leave category is required under the approved leave bank.')
        return {} # legacy unmanaged leave, backward compatibility only
    if cat not in CATEGORIES or portion not in PORTIONS or len(years)!=1 or (portion!='full' and start!=end):raise Invalid('Choose a leave category and one calendar year; half-day leave must be a single day.')
    pol=all_of(c,'work_policy');rost=all_of(c,'hr_roster');hol=all_of(c,'work_holiday');charged=[];facts=[]
    for dt in days:
        p,n,state=plan_day(e,dt,pol,rost,hol,[])
        if n is None:raise Invalid('Every requested day needs an approved schedule.')
        if n:
            if portion!='full' and (n<2 or p['end_min']-p['start_min']<2):raise Invalid('Half-day requires a divisible work schedule.')
            charged.append(dt.isoformat());facts.append((dt.isoformat(),p['id'],p.get('roster_id'),p['start_min'],p['end_min'],n,p['break_allowance']))
    if not charged:raise Invalid('No scheduled workdays in this request.')
    units=len(charged)*(2 if portion=='full' else 1);year=days[0].year
    row=next((x for x in balances(c,e['id'],year) if x['category']==cat),None)
    reserved=next((x for x in all_of(c,'work_leave') if x['id']==ignore_id and x.get('category')==cat and x.get('year')==year and x['status']=='requested'),None)
    if cat!='unpaid' and (not row or row['available_units']+(reserved['charged_units'] if reserved else 0)<units):raise Invalid('Insufficient approved leave balance after pending reservations.')
    return dict(category=cat,portion=portion,year=year,charged_dates=charged,charged_units=units,schedule_sha=hashlib.sha256(json.dumps(facts,separators=(',',':')).encode()).hexdigest())

def roster_facts(c,e,d):
    dt=iso(d.get('date'));working=d.get('working')
    if type(working)!=bool or dt<workforce.day_now().isoformat() or e['status']!='active' or not employed(e,dt):raise Invalid('A prospective roster for an active employee is required.')
    p=workforce.select_policy(all_of(c,'work_policy'),e['id'],date.fromisoformat(dt))
    if not p:raise Invalid('Approve a base work policy first.')
    if any(l['employee_id']==e['id'] and l['status'] in ('requested','approved') and l['start']<=dt<=l['end'] for l in all_of(c,'work_leave')):raise Invalid('Resolve overlapping leave before changing the roster.')
    if any(x['date']==dt for x in all_of(c,'work_holiday')):raise Invalid('Holiday override is outside this roster scope.')
    if working:
        st=bounds_int(d.get('start_min'),0,1439);en=bounds_int(d.get('end_min'),1,1440);n=bounds_int(d.get('daily_minutes'),1,1440);br=bounds_int(d.get('break_allowance'),0,1439)
        if st>=en or n+br>en-st:raise Invalid('Same-day shift must contain target minutes plus break allowance.')
    else:st,en,n,br=p['start_min'],p['end_min'],0,0
    return dict(date=dt,working=working,start_min=st,end_min=en,daily_minutes=n,break_allowance=br,policy_id=p['id'])

def evidence(eid,dt,sessions,pauses):
    day=date.fromisoformat(dt);lo=workforce.wall(day,0);hi=workforce.wall(day,1440);rows=[];ids=set();eligible=True
    for s in sessions:
        if s['employee_id']!=eid:continue
        st=workforce.parse(s['start']);en=workforce.parse(s['end']) if s.get('end') else None
        if st>=hi or (en is not None and en<=lo):continue
        ids.add(s['id']);rows.append({k:s.get(k) for k in ('id','start','end','status','policy_tracking')})
        if s['status']!='closed' or not en or st<lo or en>hi:eligible=False
    ps=[{k:p.get(k) for k in ('id','attendance_id','start','end')} for p in pauses if p['attendance_id'] in ids]
    if any(not p['end'] for p in ps):eligible=False
    sha=hashlib.sha256(json.dumps([sorted(rows,key=lambda x:x['id']),sorted(ps,key=lambda x:x['id'])],sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return sha,eligible,ids

def correction_facts(c,e,d):
    dt=iso(d.get('date'));present=d.get('present')
    if dt>=workforce.day_now().isoformat() or not employed(e,dt) or type(present)!=bool:raise Invalid('Correct only completed employment days, with explicit presence selection.')
    sha,eligible,ids=evidence(e['id'],dt,all_of(c,'attendance'),all_of(c,'work_pause'))
    if not eligible:raise Invalid('Open or cross-day evidence must be resolved separately.')
    if present:
        st=bounds_int(d.get('start_min'),0,1439);en=bounds_int(d.get('end_min'),1,1440);br=bounds_int(d.get('break_minutes'),0,1439);pc=bounds_int(d.get('pause_count'),0,50)
        if st>=en or br>=en-st or (br>0 and pc==0) or pc>br:raise Invalid('Verified break minutes/count must fit the reviewed same-day session.')
    else:st=en=br=pc=0
    return dict(date=dt,present=present,start_min=st,end_min=en,break_minutes=br,pause_count=pc,evidence_sha=sha,source_session_ids=sorted(ids))

def reviewed_correction(eid,dt,sessions,pauses,corrections):
    r=approved_for(corrections,eid,dt.isoformat())
    if not r:return None,False
    sha,eligible,_=evidence(eid,dt.isoformat(),sessions,pauses)
    return r,not eligible or r['evidence_sha']!=sha

def install(a):
    def admin(r):return a.get_actor(r)
    def personal(c,eid,year):
        return dict(today=workforce.day_now().isoformat(),employee_id=eid,leaves=[x for x in all_of(c,'work_leave') if x['employee_id']==eid],balances=balances(c,eid,year),rosters=[x for x in all_of(c,'hr_roster') if x['employee_id']==eid and x['status']=='approved'],corrections=[x for x in all_of(c,'hr_correction') if x['employee_id']==eid],year=year,notice='Management-approved leave units (two units per full day); no statutory or payroll determination.')
    @a.app.get('/hrms')
    def page(r:Request):
        admin(r);return HTMLResponse((a.ROOT/'static/hrms.html').read_text())
    @a.app.get('/people/hrms')
    def people_page(r:Request):
        a.people_actor(r);return HTMLResponse((a.ROOT/'static/hrms.html').read_text().replace('data-personal="no"','data-personal="yes"',1))
    @a.app.get('/hrms.js')
    def js(r:Request):
        return Response((a.ROOT/'static/hrms.js').read_text(),media_type='application/javascript')
    @a.app.get('/api/hrms')
    def state(r:Request,year:int=0):
        admin(r);year=year or workforce.day_now().year
        if not 2000<=year<=2100:raise Invalid('Invalid entitlement year.')
        with tx() as c:
            es=all_of(c,'employee');return dict(year=year,today=workforce.day_now().isoformat(),employees=[{k:e.get(k) for k in ('id','name','start','status','employment_end')} for e in es],balances=[{'employee_id':e['id'],**x} for e in es for x in balances(c,e['id'],year)],grants=all_of(c,'hr_leave_grant'),rosters=all_of(c,'hr_roster'),corrections=all_of(c,'hr_correction'),leaves=[x for x in all_of(c,'work_leave') if 'charged_units' in x],notice='Management policy. No automatic payroll consequences.')
    @a.app.get('/api/people/hrms')
    def mine(r:Request,year:int=0):
        s=a.people_actor(r);year=year or workforce.day_now().year
        if not 2000<=year<=2100:raise Invalid('Invalid entitlement year.')
        with tx() as c:return personal(c,s['employee_id'],year)
    @a.app.post('/api/hrms/grants')
    def grant(r:Request,d:dict):
        s=admin(r);confirm(d);year=bounds_int(d.get('year'),2000,2100);units=bounds_int(d.get('units'),1,732);cat=d.get('category');reason=clean(d.get('reason',''),600)
        if cat not in CATEGORIES or cat=='unpaid':raise Invalid('Choose a tracked entitlement category.')
        with tx() as c:
            e=a.must(c,'employee',d.get('employee_id'))
            if e['status']!='active' or year<date.fromisoformat(e['start']).year:raise Invalid('Entitlement outside active employment.')
            row=add(c,'hr_leave_grant',dict(employee_id=e['id'],year=year,category=cat,units=units,reason=reason,status='pending',prepared_by=s['email']));audit(c,s['email'],'hr.grant.prepare',row['id']);return row
    @a.app.post('/api/hrms/rosters')
    def roster(r:Request,d:dict):
        s=admin(r);confirm(d)
        with tx() as c:
            e=a.must(c,'employee',d.get('employee_id'));facts=roster_facts(c,e,d)
            if any(x['employee_id']==e['id'] and x['date']==facts['date'] and x['status'] in ('pending','approved') for x in all_of(c,'hr_roster')):raise Invalid('A roster already exists or is awaiting review for this day.')
            row=add(c,'hr_roster',dict(employee_id=e['id'],**facts,status='pending',reason=clean(d.get('reason',''),600),prepared_by=s['email']));audit(c,s['email'],'hr.roster.prepare',row['id']);return row
    def correction(c,e,d,who):
        facts=correction_facts(c,e,d);rows=all_of(c,'hr_correction')
        if any(x['employee_id']==e['id'] and x['date']==facts['date'] and (x['status']=='pending' or (x['status']=='approved' and x['evidence_sha']==facts['evidence_sha'])) for x in rows):raise Invalid('Evidence already reviewed or pending for this day.')
        row=add(c,'hr_correction',dict(employee_id=e['id'],**facts,status='pending',reason=clean(d.get('reason',''),600),prepared_by=who));audit(c,who,'hr.correction.prepare',row['id']);return row
    @a.app.post('/api/hrms/corrections')
    def admin_correction(r:Request,d:dict):
        s=admin(r);confirm(d)
        with tx() as c:return correction(c,a.must(c,'employee',d.get('employee_id')),d,s['email'])
    @a.app.post('/api/people/hrms/corrections')
    def employee_correction(r:Request,d:dict):
        s=a.people_actor(r);confirm(d)
        with tx() as c:return correction(c,a.must(c,'employee',s['employee_id']),d,s['email'])
    @a.app.post('/api/hrms/{kind}/{id}/decision')
    def decide(r:Request,kind:str,id:str,d:dict):
        s=admin(r);confirm(d);choice=d.get('decision');note=clean(d.get('note',''),600);k={'grants':'hr_leave_grant','rosters':'hr_roster','corrections':'hr_correction'}.get(kind)
        if not k or choice not in ('approve','reject'):raise Invalid('Invalid review type or decision.')
        with tx() as c:
            row=a.must(c,k,id);e=a.must(c,'employee',row['employee_id'])
            if row['status']!='pending':raise Invalid('Review already decided.')
            if row['prepared_by']==s['email']:raise HTTPException(403,'Independent review required.')
            if choice=='approve':
                if k=='hr_roster' and any(row[key]!=v for key,v in roster_facts(c,e,row).items()):raise Invalid('Base schedule changed; reject and prepare again.')
                if k=='hr_correction' and any(row[key]!=v for key,v in correction_facts(c,e,row).items()):raise Invalid('Attendance evidence changed; reject and prepare again.')
                if k=='hr_leave_grant' and e['status']!='active':raise Invalid('Employee no longer active.')
            row.update(status='approved' if choice=='approve' else 'rejected',reviewed_by=s['email'],review_note=note,reviewed_at=workforce.stamp());save(c,k,row);audit(c,s['email'],'hr.'+kind+'.'+row['status'],id);return row
