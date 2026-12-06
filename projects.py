"""Projects, task/subtask hierarchy and employee-scoped work management."""
from datetime import datetime,timezone
from fastapi import Request,HTTPException
from fastapi.responses import Response
import csv,io
from engine import Invalid,clean,iso,bounds_int
from store import tx,all_of,by_id,by_ref,add,save,audit
import studio

PROJECT_STATES={'planned','active','on_hold','completed','cancelled'}
TASK_STATES={'todo','in_progress','blocked','review','done','cancelled'}
PRIORITIES={'low','normal','high','urgent'}
def check(d):
    if d.get('confirm') is not True:raise Invalid('Explicit confirmation required.')
def get(c,k,id):
    r=by_id(c,k,id)
    if not r:raise HTTPException(404,'Record not found.')
    return r
def create_project(c,d,actor):
    studio.enforce(c,'project',d)
    code=clean(d.get('code',''),80);name=clean(d.get('name',''),200);start,end=iso(d.get('start')),iso(d.get('end'))
    if start>end or by_ref(c,'project',code.casefold()):raise Invalid('Invalid project dates or duplicate project code.')
    cl=get(c,'client',d['client_id']) if d.get('client_id') else None
    ids=d.get('member_ids',[])
    if not isinstance(ids,list) or len(ids)>150 or len(set(ids))!=len(ids):raise Invalid('Invalid project member list.')
    for id in ids:
        if get(c,'employee',id)['status']!='active':raise Invalid('Project members must be active employees.')
    state=d.get('status','planned')
    if state not in PROJECT_STATES or state=='completed':raise Invalid('Project cannot be created as completed before its work is recorded.')
    row=add(c,'project',dict(code=code,name=name,client_id=cl['id'] if cl else None,client_name=cl['name'] if cl else 'Internal',start=start,end=end,status=state,member_ids=ids,description=clean(d.get('description',''),1500,False),created_by=actor),code.casefold());audit(c,actor,'project.create',row['id']);return row

def create_task(c,d,actor,imported=False):
    studio.enforce(c,'task',d)
    p=get(c,'project',d.get('project_id'));code=clean(d.get('code',''),100);title=clean(d.get('title',''),240);start=iso(d.get('start'));due=iso(d.get('due'));owner=d.get('employee_id') or None
    if p['status'] in ('completed','cancelled'):raise Invalid('Project is closed.')
    if not p['start']<=start<=due<=p['end']:raise Invalid('Task dates must be within the project.')
    if owner and owner not in p['member_ids']:raise Invalid('Assignee is not a project member.')
    if owner and get(c,'employee',owner)['status']!='active':raise Invalid('Assignee is not active.')
    parent=get(c,'task',d['parent_id']) if d.get('parent_id') else None
    if parent and (parent['project_id']!=p['id'] or parent.get('parent_id') or parent['status'] in ('done','cancelled') or not parent['start']<=start<=due<=parent['due']):raise Invalid('Subtask must belong to an open top-level task in this project and within its dates.')
    priority=d.get('priority','normal');state=d.get('status','todo')
    if priority not in PRIORITIES or state not in TASK_STATES or (not imported and state in ('done','cancelled')):raise Invalid('Invalid task priority or initial status.')
    ref=p['id']+':'+code.casefold()
    if by_ref(c,'task',ref):raise Invalid('Duplicate task code in project.')
    row=add(c,'task',dict(code=code,project_id=p['id'],parent_id=parent['id'] if parent else None,title=title,description=clean(d.get('description',''),2000,False),employee_id=owner,start=start,due=due,priority=priority,status=state,estimate_minutes=bounds_int(d.get('estimate_minutes',0),0,525600),created_by=actor),ref);audit(c,actor,'task.create',row['id']);return row

def task_for_time(c,id,employee,dt):
    t=get(c,'task',id);p=get(c,'project',t['project_id'])
    if t['employee_id']!=employee or employee not in p['member_ids']:raise HTTPException(404,'Task not found.')
    if p['status'] in ('cancelled','completed') or t['status']=='cancelled' or not p['start']<=dt<=p['end'] or dt<t['start']:raise Invalid('Work date is outside an eligible project/task.')
    return t,p

def dependency_ids(t):return t.get('dependency_ids',[])

def pending_dependencies(t,by):
    return [k for k in dependency_ids(t) if k not in by or by[k]['status']!='done']

def set_dependencies(c,id,d,actor):
    t=get(c,'task',id);p=get(c,'project',t['project_id']);note=clean(d.get('note',''),600);ids=d.get('dependency_ids')
    if p['status'] in ('completed','cancelled') or t['status'] not in ('todo','blocked'):raise Invalid('Set dependencies before advancing the task; reopen or block it first.')
    if not isinstance(ids,list) or len(ids)>20 or any(not isinstance(k,str) for k in ids) or len(set(ids))!=len(ids) or id in ids:raise Invalid('Select up to 20 unique prerequisite tasks.')
    ts={x['id']:x for x in all_of(c,'task') if x['project_id']==p['id']}
    if any(k not in ts for k in ids):raise Invalid('Dependencies must belong to this project.')
    if any(ts[k]['status']=='cancelled' for k in ids):raise Invalid('Cancelled tasks cannot become prerequisites.')
    # Parent completion also depends on its children. Include those implicit edges in cycle detection.
    edges={k:list(ids if k==id else dependency_ids(x)) for k,x in ts.items()}
    for k,x in ts.items():
        if x.get('parent_id') in edges:edges[x['parent_id']].append(k)
    # Iterative traversal avoids Python recursion limits in large projects.
    indegree={k:0 for k in edges}
    for deps in edges.values():
        for k in deps:
            if k not in indegree:raise Invalid('Existing dependency requires repair.')
            indegree[k]+=1
    ready=[k for k,n in indegree.items() if n==0];visited=0
    while ready:
        k=ready.pop();visited+=1
        for x in edges[k]:
            indegree[x]-=1
            if indegree[x]==0:ready.append(x)
    if visited!=len(edges):raise Invalid('Circular dependency, including parent/subtask completion.')
    previous=dependency_ids(t);t['dependency_ids']=ids;save(c,'task',t);add(c,'task_update',dict(task_id=id,project_id=p['id'],status=t['status'],previous_dependencies=previous,note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'task.dependencies',id);return t

def task_update(c,id,d,actor,employee=None):
    t=get(c,'task',id);p=get(c,'project',t['project_id']);target=d.get('status');note=clean(d.get('note',''),1200)
    if employee and (t['employee_id']!=employee or employee not in p['member_ids']):raise HTTPException(404,'Task not found.')
    if p['status'] in ('completed','cancelled'):raise Invalid('Project is closed.')
    if target not in TASK_STATES:raise Invalid('Select a valid task status.')
    if employee and (target not in ('in_progress','blocked','review') or t['status'] in ('done','cancelled')):raise Invalid('Employees submit work for review; administrators approve completion.')
    ts={x['id']:x for x in all_of(c,'task') if x['project_id']==p['id']}
    if target in ('in_progress','review','done') and pending_dependencies(t,ts):raise Invalid('Complete prerequisites before advancing this task.')
    if t['status']=='done' and target!='done' and any(id in dependency_ids(x) and x['status'] in ('in_progress','review','done') for x in ts.values()):raise Invalid('Block or reopen dependent work before reopening its prerequisite.')
    if target in ('done','cancelled') and any(x.get('parent_id')==id and x['status'] not in ('done','cancelled') for x in all_of(c,'task')):raise Invalid('Resolve outstanding subtasks before closing the parent task.')
    if t.get('parent_id') and target not in ('done','cancelled') and get(c,'task',t['parent_id'])['status'] in ('done','cancelled'):raise Invalid('Reopen parent task before reopening subtask.')
    old=t['status'];t['status']=target;save(c,'task',t);add(c,'task_update',dict(task_id=id,project_id=p['id'],previous=old,status=target,note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'task.status',id);return t

def update_project(c,id,d,actor):
    p=get(c,'project',id);target=d.get('status');note=clean(d.get('note',''),1200)
    if target not in PROJECT_STATES or target==p['status']:raise Invalid('Select a different project status.')
    if target=='completed' and (not any(t['project_id']==id for t in all_of(c,'task')) or any(t['project_id']==id and t['status'] not in ('done','cancelled') for t in all_of(c,'task'))):raise Invalid('All tasks and subtasks must be resolved before project completion.')
    if target=='cancelled' and any(t['project_id']==id and t['status'] not in ('done','cancelled') for t in all_of(c,'task')):raise Invalid('Resolve or cancel tasks first.')
    studio.enforce(c,'project',{**p,'status':target})
    p['status']=target;save(c,'project',p);add(c,'project_update',dict(project_id=id,status=target,note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'project.status',id);return p

def edit_project(c,id,d,actor):
    p=get(c,'project',id);note=clean(d.get('note',''),600)
    if p['status'] in ('completed','cancelled'):raise Invalid('Reopen project before changing scope or dates.')
    start,end=iso(d.get('start')),iso(d.get('end'));name=clean(d.get('name',''),200);desc=clean(d.get('description',''),1500,False)
    if start>end or any(t['project_id']==id and not start<=t['start']<=t['due']<=end for t in all_of(c,'task')) or any(t.get('project_id')==id and not start<=t['date']<=end for t in all_of(c,'timesheet')):raise Invalid('Project dates must contain all existing task dates and work records.')
    studio.enforce(c,'project',{**p,'name':name,'description':desc,'start':start,'end':end})
    old={k:p[k] for k in ('name','description','start','end')};p.update(name=name,description=desc,start=start,end=end);save(c,'project',p);add(c,'project_update',dict(project_id=id,status=p['status'],previous_fields=old,note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'project.edit',id);return p

def edit_task(c,id,d,actor):
    t=get(c,'task',id);p=get(c,'project',t['project_id']);note=clean(d.get('note',''),600)
    if p['status'] in ('completed','cancelled') or t['status'] in ('done','cancelled'):raise Invalid('Reopen the task and project before editing.')
    start,due=iso(d.get('start')),iso(d.get('due'));priority=d.get('priority');estimate=bounds_int(d.get('estimate_minutes',0),0,525600);title=clean(d.get('title',''),240);desc=clean(d.get('description',''),2000,False)
    if priority not in PRIORITIES or not p['start']<=start<=due<=p['end']:raise Invalid('Invalid priority or dates outside the project.')
    if t.get('parent_id'):
        parent=get(c,'task',t['parent_id'])
        if not parent['start']<=start<=due<=parent['due']:raise Invalid('Subtask dates must stay within parent dates.')
    if any(x.get('parent_id')==id and not start<=x['start']<=x['due']<=due for x in all_of(c,'task')):raise Invalid('Parent task dates must contain all subtasks.')
    if any(x.get('task_id')==id and x['date']<start for x in all_of(c,'timesheet')):raise Invalid('New start date excludes existing work records.')
    studio.enforce(c,'task',{**t,'title':title,'description':desc,'start':start,'due':due,'priority':priority,'estimate_minutes':estimate})
    old={k:t[k] for k in ('title','description','start','due','priority','estimate_minutes')};t.update(title=title,description=desc,start=start,due=due,priority=priority,estimate_minutes=estimate);save(c,'task',t);add(c,'task_update',dict(task_id=id,project_id=p['id'],status=t['status'],previous_fields=old,note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'task.edit',id);return t

def state(c,today,employee=None,customer=None):
    ps=all_of(c,'project');ts=all_of(c,'task');updates=all_of(c,'task_update');times=all_of(c,'timesheet')
    all_tasks={x['id']:x for x in ts}
    if employee:ps=[p for p in ps if employee in p['member_ids']];ts=[t for t in ts if t['employee_id']==employee];times=[t for t in times if t['employee_id']==employee]
    if customer:ps=[p for p in ps if p['client_id']==customer];ts=[t for t in ts if t['project_id'] in {p['id'] for p in ps}]
    ids={p['id'] for p in ps};ts=[t for t in ts if t['project_id'] in ids];tids={t['id'] for t in ts}
    out=[]
    for p in ps:
        related=[t for t in ts if t['project_id']==p['id']];active=[t for t in related if t['status']!='cancelled'];done=sum(t['status']=='done' for t in active);basic={k:p[k] for k in ['id','code','name','status','start','end','client_name']};basic.update(task_count=len(active),done_count=done,overdue_count=sum(t['due']<today and t['status'] not in ('done','cancelled') for t in active),progress_pct=round(100*done/len(active)) if active else None)
        out.append(basic if employee or customer else {**p,**basic})
    if customer:return {'projects':out,'notice':'Project-level progress only; internal task descriptions and employee assignments are private.'}
    task_rows=[]
    for t in ts:
        own_time=[x for x in times if x.get('task_id')==t['id'] and x['status']=='approved'];safe={k:t[k] for k in ['id','code','project_id','parent_id','title','description','start','due','priority','status','estimate_minutes']};safe.update(approved_minutes=sum(x['minutes'] for x in own_time),overdue=t['due']<today and t['status'] not in ('done','cancelled'))
        safe.update(blocking_dependencies=len(pending_dependencies(t,all_tasks)))
        task_rows.append(safe if employee else {**t,**safe,'dependency_ids':dependency_ids(t)})
    return {'projects':out,'tasks':task_rows,'updates':[{k:x[k] for k in ['task_id','status','note','date']} for x in updates if x['task_id'] in tids] if employee else updates,'today':today}

def install(a):
    app=a.app
    def who(r):return a.get_actor(r)['email']
    @app.get('/api/projects')
    def projects_state(r:Request):
        who(r)
        with tx() as c:return state(c,a.today().isoformat())
    @app.post('/api/projects')
    def project_new(r:Request,d:dict):
        actor=who(r);check(d)
        with tx() as c:return create_project(c,d,actor)
    @app.post('/api/projects/{id}/status')
    def project_status(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:return update_project(c,id,d,actor)
    @app.post('/api/projects/{id}/edit')
    def project_edit(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:return edit_project(c,id,d,actor)
    @app.post('/api/projects/tasks/{id}/edit')
    def task_edit(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:return edit_task(c,id,d,actor)
    @app.post('/api/projects/{id}/members')
    def members(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:
            p=get(c,'project',id);ids=d.get('member_ids')
            if not isinstance(ids,list) or len(ids)>150 or len(ids)!=len(set(ids)):raise Invalid('Invalid member list.')
            for eid in ids:
                if get(c,'employee',eid)['status']!='active':raise Invalid('Inactive member.')
            if any(t['project_id']==id and t.get('employee_id') and t['employee_id'] not in ids and t['status'] not in ('done','cancelled') for t in all_of(c,'task')):raise Invalid('Reassign or resolve open tasks before removing employees.')
            studio.enforce(c,'project',{**p,'member_ids':ids});p['member_ids']=ids;save(c,'project',p);audit(c,actor,'project.members',id);return p
    @app.post('/api/projects/tasks')
    def task_new(r:Request,d:dict):
        actor=who(r);check(d)
        with tx() as c:return create_task(c,d,actor)
    @app.post('/api/projects/tasks/{id}/status')
    def admin_task_update(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:return task_update(c,id,d,actor)
    @app.post('/api/projects/tasks/{id}/dependencies')
    def task_dependencies(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:return set_dependencies(c,id,d,actor)
    @app.post('/api/projects/tasks/{id}/assign')
    def assign_task(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        with tx() as c:
            t=get(c,'task',id);p=get(c,'project',t['project_id']);eid=d.get('employee_id') or None
            if p['status'] in ('completed','cancelled') or t['status'] in ('done','cancelled'):raise Invalid('Closed task/project cannot be reassigned.')
            if eid and (eid not in p['member_ids'] or get(c,'employee',eid)['status']!='active'):raise Invalid('Assignee must be an active project member.')
            note=clean(d.get('note',''),600);studio.enforce(c,'task',{**t,'employee_id':eid});t['employee_id']=eid;save(c,'task',t);add(c,'task_update',dict(task_id=id,project_id=p['id'],status=t['status'],note=note,actor=actor,date=datetime.now(timezone.utc).isoformat()));audit(c,actor,'task.assign',id);return t
    @app.get('/api/people/projects')
    def my_projects(r:Request):
        s=a.people_actor(r)
        with tx() as c:return state(c,a.today().isoformat(),employee=s['employee_id'])
    @app.post('/api/people/tasks/{id}/status')
    def my_task(r:Request,id:str,d:dict):
        s=a.people_actor(r);check(d)
        with tx() as c:
            t=task_update(c,id,d,s['email'],s['employee_id']);return {'id':t['id'],'status':t['status']}
    # Customer project status only if administrator explicitly enables visibility per project.
    @app.post('/api/projects/{id}/share')
    def share_project(r:Request,id:str,d:dict):
        actor=who(r);check(d)
        if type(d.get('enabled'))!=bool:raise Invalid('Specify customer visibility.')
        with tx() as c:
            p=get(c,'project',id)
            if not p.get('client_id'):raise Invalid('Internal project cannot be shared.')
            p['customer_visible']=d['enabled'];save(c,'project',p);audit(c,actor,'project.share',id);return {'enabled':p['customer_visible']}
    @app.get('/api/portal/projects')
    def portal_projects(r:Request):
        s=a.portal_actor(r)
        with tx() as c:
            rows=state(c,a.today().isoformat(),customer=s['client_id']);allowed={p['id'] for p in all_of(c,'project') if p.get('customer_visible') and p.get('client_id')==s['client_id']};rows['projects']=[x for x in rows['projects'] if x['id'] in allowed];return rows
    @app.get('/api/work/attendance-register')
    def attendance_register(r:Request,start:str,end:str,employee_id:str=''):
        who(r);start,end=iso(start),iso(end)
        if start>end:raise Invalid('Invalid attendance range.')
        from zoneinfo import ZoneInfo
        import os
        tz=ZoneInfo(os.getenv('TZ_NAME','Asia/Kolkata'))
        with tx() as c:
            employees={e['id']:e['name'] for e in all_of(c,'employee')};rows=[]
            for v in all_of(c,'attendance'):
                local=datetime.fromisoformat(v['start']).astimezone(tz);end_local=datetime.fromisoformat(v['end']).astimezone(tz) if v.get('end') else None
                if (not employee_id or v['employee_id']==employee_id) and local.date().isoformat()<=end and (not end_local or end_local.date().isoformat()>=start):rows.append(dict(id=v['id'],employee_id=v['employee_id'],employee_name=employees.get(v['employee_id'],'Unknown'),start=v['start'],end=v.get('end'),local_date=local.date().isoformat(),start_local=local.isoformat(),end_local=end_local.isoformat() if end_local else None,status=v['status'],elapsed_seconds=v.get('elapsed_seconds'),source=v.get('source','employee_session')))
            return {'rows':rows,'timezone':str(tz),'notice':'Elapsed sessions are not approved working or billable time. Imported sessions are identified separately.'}

    @app.get('/api/work/attendance-register.csv')
    def attendance_csv(r:Request,start:str,end:str,employee_id:str=''):
        d=attendance_register(r,start,end,employee_id);buf=io.StringIO();w=csv.writer(buf);w.writerow(['Employee','Organisation local check-in','Organisation local check-out','Elapsed seconds','Source','Status','Time zone'])
        def safe(s):
            v=str(s or '');return "'"+v if v.startswith(('=','+','-','@','\t','\r')) else v
        for x in d['rows']:w.writerow([safe(x['employee_name']),x['start_local'],x['end_local'] or '',x['elapsed_seconds'] if x['elapsed_seconds'] is not None else '',x['source'],x['status'],d['timezone']])
        return Response(buf.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="attendance-register.csv"'})
