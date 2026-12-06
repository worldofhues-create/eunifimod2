import json,sys
from datetime import date,datetime,timezone
from store import tx,add,all_of,by_ref
import books,workforce
with tx() as c:
    if sys.argv[1]=='create':
        e=add(c,'employee',dict(name='Synthetic upgrade employee',email='upgrade@example.test',start='2026-10-01',status='active',gross=1000000))
        add(c,'work_policy',dict(employee_id='',effective='2026-10-01',workdays=[0,1,2,3,4],start_min=540,end_min=1020,break_allowance=30,daily_minutes=450,weekly_minutes=2250,grace=10,task_lead_days=1,reminder_min=600,max_pauses=2,escalate_after=2,attendance_reminders=True,task_reminders=True,daily_reports=False,weekly_reports=True,monthly_reports=True,email_enabled=False,require_task_for_assignment=False),'organisation:2026-10-01')
        add(c,'attendance',dict(employee_id=e['id'],start='2026-11-23T09:00:00+05:30',end='2026-11-23T17:00:00+05:30',status='closed',policy_tracking=True,elapsed_seconds=28800))
        add(c,'work_leave',dict(employee_id=e['id'],start='2026-11-24',end='2026-11-24',status='approved',reason='Synthetic unmanaged leave'))
        books.post(c,'manual','R21-UPGRADE','2026-11-01',[books.line('1100',100000),books.line('3100',credit=100000)],'fixture@example.test','Synthetic migration fixture','financing')
        r=workforce.report(c,date(2026,11,23),date(2026,11,24),datetime(2026,11,25,tzinfo=timezone.utc));add(c,'work_report',dict(kind='daily',period_end='2026-11-24',data=r),'daily:2026-11-24')
    saved=by_ref(c,'work_report','daily:2026-11-24');live=workforce.report(c,date(2026,11,23),date(2026,11,24),datetime(2026,11,25,tzinfo=timezone.utc))
    assert saved['data']['days'][0]['net_presence_minutes']==480 and live['days'][0]['net_presence_minutes']==480 and live['days'][1]['scheduled_minutes']==0
    print(json.dumps(dict(journals=all_of(c,'journal'),employee=all_of(c,'employee'),attendance=all_of(c,'attendance'),leaves=all_of(c,'work_leave'),saved=saved,statements=books.statements(c,'2026-11-01','2026-11-30')),sort_keys=True))
