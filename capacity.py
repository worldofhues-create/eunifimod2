"""Read-only, explicitly bounded resource planning based on approved schedules.
Task estimates are not actual effort or a promise of delivery.
"""
from datetime import date,timedelta
from engine import iso,Invalid
from store import all_of,tx
from fastapi import Request
from fastapi.responses import HTMLResponse,Response
import hrms,workforce

def build(c,start,end,as_of):
    if start<as_of or end<start or (end-start).days>92:raise Invalid('Choose a current/future range of at most 93 days.')
    days=workforce.date_range(start,end);employees={x['id']:x for x in all_of(c,'employee') if x['status']=='active'};projects={p['id']:p for p in all_of(c,'project')};tasks=[t for t in all_of(c,'task') if t['status'] not in ('done','cancelled') and projects.get(t['project_id'],{}).get('status') in ('active','planned')];parents={t['parent_id'] for t in all_of(c,'task') if t.get('parent_id') and t['status']!='cancelled'}
    policies=all_of(c,'work_policy');rosters=all_of(c,'hr_roster');holidays=all_of(c,'work_holiday');leaves=all_of(c,'work_leave');approved={}
    for t in all_of(c,'timesheet'):
        if t.get('task_id') and t['status']=='approved' and t['date']<=as_of.isoformat():approved[t['task_id']]=approved.get(t['task_id'],0)+t['minutes']
    memo={}
    def available(eid,dt):
        key=(eid,dt)
        if key not in memo:memo[key]=hrms.plan_day(employees[eid],dt,policies,rosters,holidays,leaves)[1]
        return memo[key]
    load={};issues=[];planned=[]
    for t in tasks:
        est=t['estimate_minutes'];remaining=max(0,est-approved.get(t['id'],0));eid=t.get('employee_id');p=projects[t['project_id']]
        row=dict(id=t['id'],title=t['title'],project=p['name'],employee_id=eid,employee=employees.get(eid,{}).get('name','Unassigned'),start=t['start'],due=t['due'],status=t['status'],estimate_minutes=est,approved_minutes=approved.get(t['id'],0),remaining_minutes=remaining,planned_minutes=0,reason=None)
        if t['id'] in parents:
            row['reason']='parent_estimate_excluded' # avoid double counting, requires leaf estimate split
        elif est<=0:row['reason']='missing_estimate'
        elif remaining==0:row['reason']='estimate_consumed_open_task'
        elif not eid or eid not in employees:row['reason']='unassigned_or_inactive'
        else:
            lo=max(as_of,date.fromisoformat(t['start']));hi=date.fromisoformat(t['due'])
            if hi<lo:row['reason']='overdue_unplanned'
            elif (hi-lo).days>365:row['reason']='horizon_exceeds_one_year'
            else:
                slots=[(lo+timedelta(days=i),available(eid,lo+timedelta(days=i))) for i in range((hi-lo).days+1)]
                if any(v is None for _,v in slots):row['reason']='unconfigured_schedule'
                elif not sum(v for _,v in slots):row['reason']='no_working_capacity'
                else:
                    # Proportional integer allocation over the entire remaining task window, not just selected report dates.
                    total=sum(v for _,v in slots);cum=0;prior=0
                    for day,v in slots:
                        cum+=v;allocated=remaining*cum//total-prior;prior+=allocated
                        if start<=day<=end and allocated:
                            k=(eid,day);load[k]=load.get(k,0)+allocated;row['planned_minutes']+=allocated
        if row['reason']:issues.append({k:row[k] for k in ('id','title','project','employee','remaining_minutes','reason')})
        planned.append(row)
    rows=[];summaries=[]
    for eid,e in employees.items():
        rr=[]
        for d in days:
            cap=available(eid,d);demand=load.get((eid,d),0);r=dict(employee_id=eid,employee=e['name'],date=d.isoformat(),capacity_minutes=cap,demand_minutes=demand,overload_minutes=max(0,demand-cap) if cap is not None else None);rr.append(r)
        rows+=rr;summaries.append(dict(employee_id=eid,employee=e['name'],capacity_minutes=None if any(r['capacity_minutes'] is None for r in rr) else sum(r['capacity_minutes'] for r in rr),demand_minutes=sum(r['demand_minutes'] for r in rr),overload_minutes=sum(r['overload_minutes'] or 0 for r in rr),unconfigured_days=sum(r['capacity_minutes'] is None for r in rr)))
    return dict(start=start.isoformat(),end=end.isoformat(),as_of=as_of.isoformat(),employees=summaries,days=rows,tasks=planned,issues=issues,notice='Leaf estimates less approved effort, proportionally scheduled over future approved working capacity. Parent estimates excluded; dependency feasibility and overtime require human planning. No schedule or payroll mutation.')

def install(a):
    @a.app.get('/api/projects/capacity')
    def plan(r:Request,start:str,end:str):
        a.get_actor(r)
        with tx() as c:return build(c,date.fromisoformat(iso(start)),date.fromisoformat(iso(end)),workforce.day_now())
