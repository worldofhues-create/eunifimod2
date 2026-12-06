"""R19 ledger-derived CEO/Board management pack. One frozen source snapshot.
No reference/synthetic template numbers are imported into live outputs. Unavailable
metrics remain explicit. This is a provisional management pack, never an audit opinion.
"""
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal,ROUND_HALF_UP
import hashlib,json
from fastapi import Request
from fastapi.responses import Response
from engine import Invalid,month_date
from store import tx,all_of,by_ref,add,audit,blob,get_blob,INSTANCE
from render import ENV,LOGO,money
from weasyprint import HTML
import books,controls,fpna,workforce

TEMPLATE='monthly-ceo-board-v2'
UNAVAILABLE='Unavailable'
NOTICE='PROVISIONAL MANAGEMENT PACK - Not approved statutory accounts, audited statements or a certified Board report.'

def m(x):return money(x) if type(x)==int else UNAVAILABLE

def ratio(n,d):
    return str((Decimal(n)*100/Decimal(d)).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))+'%' if d and d>0 else UNAVAILABLE

def hours(n):return str((Decimal(n)/60).quantize(Decimal('.1'),rounding=ROUND_HALF_UP))+' h' if type(n)==int else UNAVAILABLE

def table(title,headers,rows):return dict(title=title,headers=headers,rows=rows or [['No recorded items']+['']*(len(headers)-1)])
def section(name,title,subtitle,tables=None,notes=None,metrics=None):return dict(name=name,title=title,subtitle=subtitle,tables=tables or [],notes=notes or [],metrics=metrics or [])
def accounting_rows(d):return {r['account']:r for r in d['trial_balance']}
def movement(r):return r['debits']-r['credits']

def build_context(c,a,month):
    start=month_date(month,1);end=month_date(month,31)
    if end>=a.today():raise Invalid('Board management pack requires a completed calendar month.')
    d=a.compute_cfo(month,connection=c);prior_end=start-timedelta(days=1);prior_start=prior_end.replace(day=1)
    prior=books.statements(c,prior_start.isoformat(),prior_end.isoformat());prior_present=bool(prior['journals'])
    fy_start=date(start.year if start.month>=4 else start.year-1,4,1)
    ytd=books.statements(c,fy_start.isoformat(),end.isoformat())
    cutoff=by_ref(c,'migration_cutoff','opening');prior_available=prior_present and (not cutoff or prior_start.isoformat()>cutoff['date'])
    ytd_available=bool(ytd['journals']) and (not cutoff or fy_start.isoformat()>cutoff['date'])
    # Prior/current comparisons are recorded activity only, not assertions of completeness.
    journals=[j for j in all_of(c,'journal') if j['date']<=end.isoformat()]
    attendance=workforce.report(c,start,end,datetime.combine(a.today(),datetime.min.time(),tzinfo=timezone.utc));attendance.pop('as_of',None);attendance.pop('days',None)
    close=controls.close_review(c,month,a.today().isoformat())
    invoices=[x for x in all_of(c,'invoice') if x['status']=='issued' and start.isoformat()<=x['issue_date']<=end.isoformat()]
    payments=[x for x in all_of(c,'payment') if x['status']=='confirmed' and start.isoformat()<=x['received_date']<=end.isoformat()]
    credit_notes=[x for x in all_of(c,'credit_note') if start.isoformat()<=x['date']<=end.isoformat()]
    times=[x for x in all_of(c,'timesheet') if x['status']=='approved' and start.isoformat()<=x['date']<=end.isoformat()]
    manifest=dict(ledger_sha=fpna.ledger_sha(c,end.isoformat()),journal_ids=[j['id'] for j in journals],period_journal_ids=[j['id'] for j in d['journals']],issued_invoice_ids=[x['id'] for x in invoices],confirmed_payment_ids=[x['id'] for x in payments],credit_note_ids=[x['id'] for x in credit_notes],approved_timesheet_ids=[x['id'] for x in times],budget_id=d['fpna']['budget_id'],forecast_id=d['fpna']['forecast']['id'] if d['fpna']['forecast'] else None,weekly_forecast_id=d['forecast']['id'] if d['forecast'] else None,opening_migration_id=cutoff['id'] if cutoff else None,allocation_id=d['profitability']['allocation_id'])
    return dict(template=TEMPLATE,audience='CEO_BOARD',currency='INR',classification='INTERNAL_CONFIDENTIAL',status='provisional',month=month,as_of=d['as_of'],instance=INSTANCE.public(),current=d,prior=prior if prior_available else None,prior_period=prior_start.strftime('%Y-%m'),ytd=ytd if ytd_available else None,ytd_start=fy_start.isoformat(),attendance=attendance,close_blockers=close['blockers'],activity=dict(gross_invoiced=sum(x['gross'] for x in invoices),net_invoiced=sum(x['base'] for x in invoices),cash_collected=sum(x['amount'] for x in payments),withholding_recorded=sum(x['tds'] for x in payments),issued_count=len(invoices),confirmed_count=len(payments)),source_manifest=manifest,manifest_sha=fpna.sha(manifest))

def sections(s):
    d=s['current']; prior=s['prior']; ytd=s['ytd']; t=accounting_rows(d); p=d['pnl']; b=d['balance_sheet']; f=d['cash_flow']; fp=d['fpna']; att=s['attendance']; w=d['workforce']; st=d['statutory_book_summary']; at=d['asset_treasury']; payroll=d['structured_payroll']; month=s['month']; asof=date.fromisoformat(s['as_of']); ar=d['ar_control']; ap=d['payable_control']; outstanding=d['receivables']; active=[x for x in outstanding if x['balance']>0]; overdue=sum(x['balance'] for x in active if x['due_date']<s['as_of']); aged30=sum(x['balance'] for x in active if (asof-date.fromisoformat(x['due_date'])).days>30); revenue=-movement(t['4100']); ebitda=p['profit']+sum(movement(t[k]) for k in ('5400','5500','5600')); actions=[]
    if overdue:actions.append(('Collections','Review overdue customer invoices',m(overdue),'Receivables register; balance at cutoff','Finance','Review and assign; no collection assumed'))
    if fp['variance'] and fp['variance']['profit']<0:actions.append(('Profitability','Review adverse recorded profit variance',m(-fp['variance']['profit']),'Latest recorded budget version; may be retrospective','CFO','Review expense and revenue drivers'))
    forecast=fp['forecast']; weekly=d['forecast']; weekly_stale=bool(weekly and (weekly['opening_cash']!=f['closing'] or weekly['unmapped']!=f['unmapped']))
    if forecast and not forecast['stale']:
        gap=max(x['reserve_gap'] for x in forecast['scenarios']['downside'])
        if gap:actions.append(('Liquidity','Review downside reserve gap',m(gap),'Saved management assumptions; no probability assigned','CFO','Approve alternatives only after review'))
    if s['close_blockers']:actions.append(('Assurance','Resolve posting-freeze blockers',str(len(s['close_blockers']))+' blockers','Current close review at report generation','Controller','Review source records before freeze'))
    if st['tds_overdue']:actions.append(('Tax','Review outstanding withholding principal past reviewed due date',m(st['tds_overdue']),'Reviewed liability register; official status unverified','Tax reviewer','Verify applicability and deposit evidence'))
    if not actions:actions.append(('Assurance','Validate accounting coverage and actual company records',UNAVAILABLE,'No quantified rule triggered; provisional dataset','Controller','Do not infer full compliance from a clear rule set'))
    score=[]
    for k,label,val in [('revenue','Total posted income',p['income']),('expense','Posted expenses',p['expenses']),('profit','Net result',p['profit'])]:
        prev=prior['pnl'][{'revenue':'income','expense':'expenses','profit':'profit'}[k]] if prior else None;bu=fp['budget'][k] if fp['budget'] else None
        score.append([label,m(prev),m(val),m(bu),m(val-bu) if bu is not None else UNAVAILABLE])
    score += [['Recorded cash',m(prior['cash_flow']['closing']) if prior else UNAVAILABLE,m(f['closing']),UNAVAILABLE,UNAVAILABLE],['Receivables control',m(accounting_rows(prior)['1200']['closing']) if prior else UNAVAILABLE,m(ar['book']),UNAVAILABLE,UNAVAILABLE]]
    pages=[]
    pages.append(section('Executive','Value, accounted for.','CEO & Board / completed monthly management snapshot', [table('Material decisions for review',['Area','Decision','Exposure','Suggested owner'],[[x[0],x[1],x[2],x[4]] for x in actions[:5]])],['Figures are from recorded books. Bank balances are not independent bank certifications; historical migration and statutory qualification remain open.', 'Gross profit and fully allocated client margin are unavailable until direct-cost and coverage mapping is complete.'],[('Service revenue',m(revenue)),('Net result',m(p['profit'])),('Recorded cash',m(f['closing'])),('Past-due AR',m(overdue))]))
    pages.append(section('Scorecard','Performance against plan.','Recorded actuals, comparisons and budget assumptions are separately labelled.',[table('Monthly scorecard',['Measure',s['prior_period']+' recorded',month+' recorded','Latest budget','Actual - budget'],score),table('Other performance measures',['Measure','Value','Basis'],[['EBITDA proxy',m(ebitda),'Net result + posted depreciation, interest and income tax; not adjusted EBITDA'],['Billable utilisation',str(w['utilisation_pct'])+'%' if w['utilisation_pct'] is not None else UNAVAILABLE,'Approved billable minutes / configured capacity'],['Revenue concentration (top three clients)',ratio(sum(sorted([max(0,x['recognised']) for x in d['clients']],reverse=True)[:3]),revenue) if revenue>0 and all(x['recognised']>=0 for x in d['clients']) and sum(x['recognised'] for x in d['clients'])==revenue else UNAVAILABLE,'Only when customer allocations reconcile to non-negative service revenue']])],['Prior-month and YTD comparisons are unavailable when no recorded history or migration coverage is available; recorded comparisons may still be incomplete. Expense variance is arithmetic, not a favourable/unfavourable score.']))
    p_rows=[]
    for r in d['trial_balance']:
        if r['type'] in ('income','expense') and (movement(r) or (prior and movement(accounting_rows(prior)[r['account']])) or (ytd and movement(accounting_rows(ytd)[r['account']]))):
            sign=-1 if r['type']=='income' else 1; p_rows.append([r['account']+' / '+r['name'],m(sign*movement(r)),m(sign*movement(accounting_rows(prior)[r['account']])) if prior else UNAVAILABLE,m(sign*movement(accounting_rows(ytd)[r['account']])) if ytd else UNAVAILABLE])
    p_rows.append(['Net result',m(p['profit']),m(prior['pnl']['profit']) if prior else UNAVAILABLE,m(ytd['pnl']['profit']) if ytd else UNAVAILABLE])
    pages.append(section('Profit & loss','Recorded profit and loss.','Posted income and expenditure; no forecast amounts enter the books.',[table('Account-level statement',['Account / measure','Current period','Prior period','Recorded FY-to-date'],p_rows)],['Zero-activity account rows omitted; full trial balance is in the JSON export. Gross profit / direct versus indirect allocation: unavailable. Mechanical EBITDA proxy includes other recorded income and expenses. Management-book depreciation is not statutory tax depreciation.']))
    bs=[]
    for r in d['trial_balance']:
        if r['type'] in ('asset','liability','equity') and (r['opening'] or r['closing'] or r['debits'] or r['credits']):
            sign=1 if r['type']=='asset' else -1;bs.append([r['account']+' / '+r['name'],m(sign*r['opening']),m(sign*r['closing']),m(sign*(r['closing']-r['opening']))])
    opening_equity=-sum(r['opening'] for r in d['trial_balance'] if r['type'] in ('equity','income','expense'));bs.append(['Equity including cumulative earnings',m(opening_equity),m(b['equity']),m(b['equity']-opening_equity)])
    pages.append(section('Balance sheet','The financial position.','Opening and closing recorded balances; INR, accrual management books.',[table('Account balances',['Account','Opening','Closing','Movement'],bs)],['Assets '+m(b['assets'])+' = liabilities '+m(b['liabilities'])+' + equity '+m(b['equity'])+'. '+('Balanced.' if b['balanced'] else 'CONTROL FAILURE.'),'Zero-activity account rows omitted; full trial balance is in the JSON export. Current/non-current debt split and verified working capital are unavailable because maturity classification is not qualified.']))
    pages.append(section('Cash flow','Cash movement, explained.','Direct recorded cash classification from posted journals.',[table('Cash flow statement',['Measure','Current','Prior'],[[k.replace('_',' ').title(),m(f[k]),m(prior['cash_flow'][k]) if prior else UNAVAILABLE] for k in ('opening','operating','investing','financing','closing','unmapped')]),table('Treasury controls',['Mapped account','Book balance','Imported lines','Unmatched lines'],[[x['account']+' / '+x['label'],m(x['book_balance']),str(x['imported_lines']),str(x['unmatched_lines'])] for x in at['banks']])],['Recorded cash excludes unmapped bank movements and gateway clearing. Imported statement lines do not independently certify the closing balance. Depreciation is non-cash.']))
    act=s['activity'];commercial=[[k.replace('_',' ').title(),m(v) if not k.endswith('_count') else str(v)] for k,v in act.items()]+[['Deferred service revenue at cutoff',m(-t['2200']['closing'])],['Fully qualified contracted backlog',UNAVAILABLE],['Unbilled earned revenue',UNAVAILABLE]]
    pages.append(section('Commercial','From work to revenue.','Separate invoice, receipt, recognition and time-cost measures.',[table('Commercial activity',['Measure','Recorded amount / count'],commercial),table('Client economics',['Client','Recognised revenue','Approved time cost','After time cost only','AR book'],[[x['name'],m(x['revenue']),m(x['allocated_time_cost']),m(x['contribution_after_priced_time']),m(next((z['receivable'] for z in d['clients'] if z['client_id']==x['client_id']),None))] for x in fp['client_contribution']])],['Approved time cost is a management allocation, not an extra accounting expense. Full client profitability, unbilled earned revenue and committed backlog require additional allocation and recognition controls.']))
    if d.get('profitability',{}).get('status')=='reviewed':
        q=d['profitability'];pages[-1]['tables'].append(table('Reviewed ledger allocation',['Client / project','Income','Expense','Result'],[[x['client']+(' / '+x['project'] if x['project'] else ''),m(x['income']),m(x['expense']),m(x['profit'])] for x in q['rows']]+[['Total / reconciled to P&L',m(q['totals']['income']),m(q['totals']['expense']),m(q['totals']['profit'])]]));pages[-1]['notes'].append('Reviewed management allocation ID: '+q['allocation_id']+'. Corporate costs are separately disclosed; no additional estimated time costs are posted.')
    elif d.get('profitability',{}).get('status')=='stale':pages[-1]['notes'].append('Full cost allocation is stale and excluded from the report.')
    attendance={x['employee_id']:x for x in att['employees']}
    pages.append(section('Workforce','Cost, capacity and effort.','Attendance and submitted effort do not establish billing eligibility.',[table('Approved effort',['Employee','Scheduled','Known presence','Approved effort','Billable','Cost','Coverage'],[[x.get('name',x['employee_id']),hours(attendance.get(x['employee_id'],{}).get('scheduled_minutes')) if attendance.get(x['employee_id'],{}).get('complete') else UNAVAILABLE,hours(attendance.get(x['employee_id'],{}).get('known_presence_minutes')) if attendance.get(x['employee_id'],{}).get('complete') else UNAVAILABLE,hours(x['approved_minutes']),hours(x['billable_minutes']),m(x['allocated_cost']) if not x['unpriced_minutes'] else UNAVAILABLE,'Incomplete' if not attendance.get(x['employee_id'],{}).get('complete') or x['unpriced_minutes'] else 'Recorded'] for x in w['employees']]),table('Payroll components',['Reviewed measure','Amount'],[[k.replace('_',' ').title(),m(payroll[k])] for k in ('gross','employer_cost','reimbursements','deductions','net')])],['Historical headcount coverage is not independently verified; no FTE, productive activity or salary-deduction conclusions are inferred. '+w['coverage']]))
    bands=[('Not yet due',lambda n:n<=0),('1-30 days',lambda n:1<=n<=30),('31-60 days',lambda n:31<=n<=60),('61-90 days',lambda n:61<=n<=90),('Over 90 days',lambda n:n>90)]
    aging=[[label,m(sum(x['balance'] for x in active if fn((asof-date.fromisoformat(x['due_date'])).days))),str(sum(fn((asof-date.fromisoformat(x['due_date'])).days) for x in active))] for label,fn in bands]
    pages.append(section('Receivables','Collect what has been earned.','Due-date ageing on open invoice book balances; withholding is not a cash receipt.',[table('Ageing',['Age band','Amount','Invoices'],aging),table('Outstanding invoices',['Invoice','Due','Outstanding'],[[x['ref'],x['due_date'],m(x['balance'])] for x in sorted(active,key=lambda v:v['due_date'])]),table('Subledger assurance',['Control','Book','Register','Status'],[[name,m(v['book']),m(v['subledger']),'Reconciled' if v['reconciled'] else 'Review'] for name,v in [('Receivables',ar),('Payables',ap),('Refund liability',d['refund_control'])]])],['Overdue exposure '+m(overdue)+'; aged over 30 days '+m(aged30)+'. Negative or unmatched invoice balances must be reviewed separately.']))
    weekly_rows=[]
    if weekly:
        weekly_rows=[[x['week'],m(weekly['scenarios']['base']['rows'][i]['closing']),m(weekly['scenarios']['downside']['rows'][i]['closing']),m(weekly['scenarios']['upside']['rows'][i]['closing'])] for i,x in enumerate(weekly['weekly'])]
    pages.append(section('Treasury','The next thirteen weeks.','Saved management scenario; negative cash means a funding gap, not available bank funds.',[table('Weekly cash projection',['Week beginning','Base close','Downside close','Upside close'],weekly_rows or [[UNAVAILABLE,'No saved weekly forecast','','']]),table('Current obligations',['Measure','Recorded balance'],[['Open payables',m(ap['subledger'])],['Overdue payables',m(sum(x['open'] for x in d['payables'] if x['due_date']<s['as_of']))],['Customer refunds payable',m(d['refund_control']['subledger'])],['Razorpay clearing',m(t['1130']['closing'])],['Unmapped bank movements',m(f['unmapped'])]])],['STALE relative to recorded cash - do not use for decisions.' if weekly_stale else ('Saved weekly forecast; freshness checked against recorded cash and unmapped balances only.' if weekly else 'No 13-week model available. No figures invented.')]))
    pages.append(section('Tax & controls','Compliance evidence, not a claim.','Reviewed book tax balances and evidence status; no official government reconciliation.',[table('Reviewed GST book activity',['Component','Externally recorded sales GST','Reviewed purchase GST','Book ITC reclassified','ITC reversed'],[[k.upper(),m(st['externally_recorded_sales_gst'][k]),m(st['purchase_tax'][k]),m(st['book_itc_reclassified'][k]),m(st['itc_reversed'][k])] for k in ('cgst','sgst','igst','total')]),table('Withholding',['Measure','Amount'],[[k.replace('_',' ').title(),m(st[k])] for k in ('tds_withheld','tds_deposited','tds_open','tds_overdue')]),table('Customer tax book records',['Invoice','GST','Expected TDS','Recorded TDS','Official match'],[[x['ref'],m(x['gst']),m(x['expected_tds']),m(x['recorded_tds']),x['official_match']] for x in d['tax_exceptions']])],['Externally issued sales register covers reviewed original PDFs only; historical imports may have aggregate GST only. Native GST issuance, statutory credit notes, official filing status and eligibility remain unqualified.']))
    scenario_rows=[]
    if forecast:
        scenario_rows=[[x['month'],label,m(x['pnl']['profit']),m(x['balance_sheet']['assets']),m(x['cash_flow']['closing']),m(x['reserve_gap'])] for label,rs in forecast['scenarios'].items() for x in rs]
    pages.append(section('Scenarios','Anticipate before acting.','Integrated management forecast / scenarios are not predictions or commitments.',[table('Scenario outcomes',['Month','Scenario','Profit','Assets','Closing cash','Reserve gap'],scenario_rows or [[UNAVAILABLE,'No saved model','','','','']])],(['STALE - source ledger has changed.' if forecast['stale'] else 'Saved scenario uses matching source ledger.',forecast['qualification'],'Assumption rationale: '+forecast['reason']] if forecast else ['No integrated scenario available. No forecasts or confidence scores fabricated.'])))
    pages.append(section('Decisions','Management actions.','Deterministic findings requiring a named decision owner. No external action is initiated.',[table('Proposed decision register',['Area','Action','Exposure','Evidence / basis','Suggested owner','Next step'],[list(x) for x in actions]),table('Additional review suggestions',['Recommendation'],[[x] for x in d['recommendations']])],['Suggested owners are roles, not assigned individuals. No action is an authorisation, tax determination or guaranteed financial outcome.']))
    pages.append(section('Assurance','What can be relied upon?','Reconciliation and coverage checks at generation; not a statutory period close.',[table('Control summary',['Control','Book','Register','Result'],[[name,m(v['book']),m(v['subledger']),'Reconciled' if v['reconciled'] else 'Review'] for name,v in [('Receivables',ar),('Payables',ap),('Refund liability',d['refund_control']),('TDS liability',st['tds_control']),('Book ITC',st['itc_control'])]+list(at['asset_controls'].items())]),table('Posting-freeze blockers',['Current review finding'],[[x] for x in s['close_blockers']] or [['No current supported freeze blocker detected. Not statutory clearance.']])],d['exceptions']))
    pages.append(section('Assets & liabilities','Capital and commitments.','Management book asset and reviewed liability registers.',[table('Fixed asset schedule',['Asset','Cost','Accumulated dep.','Carrying value','Status'],[[x['tag']+' / '+x['name'],m(x['cost']),m(x['accumulated']),m(x['book_value']),x['status']] for x in at['assets']]),table('Payroll liability control',['Category','Book','Reviewed register','Status'],[[k,m(v['book']),m(v['register']),'Reconciled' if v['reconciled'] else 'Review'] for k,v in payroll['controls'].items()]),table('Vendor open balances',['Vendor','Reference','Due','Open'],[[x['vendor'],x['reference'],x['due_date'],m(x['open'])] for x in d['payables'] if x['open']])],['Unposted book depreciation '+m(at['unposted_depreciation'])+'. Statutory depreciation, leases and maturity schedules remain unqualified.']))
    manifest=s['source_manifest'];pages.append(section('Evidence','One frozen source record.','Snapshot provenance and metric boundaries / drill-down through authorised Books and source registers.',[table('Snapshot manifest',['Source','Reference / count'],[['Ledger SHA-256',manifest['ledger_sha']],['Journal counts / through cutoff / month',str(len(manifest['journal_ids']))+' / '+str(len(manifest['period_journal_ids']))],['Invoice / payment / credit-note counts',' / '.join(str(len(manifest[k])) for k in ('issued_invoice_ids','confirmed_payment_ids','credit_note_ids'))],['Approved timesheets',str(len(manifest['approved_timesheet_ids']))],['Budget / integrated forecast',str(manifest['budget_id'] or UNAVAILABLE)+' / '+str(manifest['forecast_id'] or UNAVAILABLE)],['Weekly forecast / opening migration',str(manifest['weekly_forecast_id'] or UNAVAILABLE)+' / '+str(manifest['opening_migration_id'] or UNAVAILABLE)]]),table('Metric basis',['Metric','Source / definition'],[['P&L','Posted debit/credit movements within the period'],['Balance sheet','Closing trial balance and cumulative earnings'],['Cash flow','Posted cash-account movement, flow classification'],['Invoice ageing','Gross less confirmed cash, withholding and applied commercial credits'],['Time cost','Approved allocation, excludes unpriced effort and other direct costs'],['Scenario','Saved explicit assumption set, never a journal']])],['Manifest SHA-256: '+s['manifest_sha'],'This report is confidential and provisional. Full source IDs and the frozen calculation data are included in the JSON export.']))
    return pages

def render(s,sha):
    html=ENV.get_template('board_pack.html').render(s=s,sections=sections(s),logo=LOGO,sha=sha,notice=NOTICE)
    return HTML(string=html).write_pdf()

def create(c,a,month,actor):
    s=build_context(c,a,month);fingerprint=fpna.sha(s);existing=by_ref(c,'cfo_board_pack',fingerprint)
    if existing:return existing
    pdf=render(s,fingerprint);pdf_sha=hashlib.sha256(pdf).hexdigest();pdf_id=blob(c,'cfo-board-'+month+'.pdf','application/pdf',pdf)
    row=add(c,'cfo_board_pack',dict(month=month,sha=fingerprint,pdf_sha=pdf_sha,pdf_id=pdf_id,created_at=datetime.now(timezone.utc).isoformat(),created_by=actor,status='provisional',snapshot=s),fingerprint)
    audit(c,actor,'cfo.board_pack.create',row['id']);return row

def public(row):return {k:v for k,v in row.items() if k not in ('snapshot','pdf_id')}
def checked(c,a,id):
    row=a.must(c,'cfo_board_pack',id)
    if fpna.sha(row['snapshot'])!=row['sha'] or row['ref']!=row['sha']:raise Invalid('Saved report integrity check failed.')
    return row

def install(a):
    @a.app.post('/api/cfo/board-packs')
    def generate(r:Request,d:dict):
        actor=a.get_actor(r);controls.confirm(d)
        with tx() as c:return public(create(c,a,d.get('month'),actor['email']))
    @a.app.get('/api/cfo/board-packs')
    def index(r:Request):
        a.get_actor(r)
        with tx() as c:return [public(x) for x in all_of(c,'cfo_board_pack')][-100:]
    @a.app.get('/api/cfo/board-packs/{id}.json')
    def export(r:Request,id:str):
        a.get_actor(r)
        with tx() as c:row=checked(c,a,id)
        return Response(json.dumps(row,ensure_ascii=False),media_type='application/json',headers={'Content-Disposition':'attachment; filename="cfo-board-snapshot.json"'})
    @a.app.get('/api/cfo/board-packs/{id}.pdf')
    def pdf(r:Request,id:str):
        a.get_actor(r)
        with tx() as c:
            row=checked(c,a,id);b=get_blob(c,row['pdf_id'])
            if not b or hashlib.sha256(b['data']).hexdigest()!=row['pdf_sha']:raise Invalid('Saved report document integrity check failed.')
            return Response(b['data'],media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="cfo-board-'+row['month']+'.pdf"'})
