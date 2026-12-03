"""Accounting kernel. Integer paise; transaction is supplied by caller. No demo entries."""
from collections import defaultdict
from datetime import date
from engine import Invalid, iso, clean
from store import all_of, by_ref, add, audit

# Standard single-entity INR chart; clearing is intentionally separate from verified bank.
CHART={
 '1100':('Bank / primary (mapping required)','asset','cash'), '1110':('Cash on hand','asset','cash'),
 '1120':('Unmapped bank movements','asset','clearing'), '1130':('Razorpay clearing','asset','clearing'),
 '1200':('Trade receivables','asset','ar'), '1210':('TDS receivable','asset','tax'), '1220':('GST input credit','asset','tax'),
 '1300':('Prepayments','asset','other'), '1500':('Fixed assets','asset','other'), '1590':('Accumulated depreciation','asset','other'),
 '2100':('Trade payables','liability','ap'), '2200':('Deferred service revenue','liability','deferred'),
 '2210':('Customer advances','liability','other'), '2220':('Customer refunds payable','liability','other'), '2300':('GST payable','liability','tax'), '2310':('TDS payable','liability','tax'),
 '2400':('Salary payable','liability','payroll'), '2410':('Payroll deductions pending classification','liability','clearing'),
 '2500':('Loans payable','liability','other'), '3100':('Capital','equity','other'), '3200':('Retained earnings','equity','other'),
 '4100':('Service revenue','income','revenue'), '4200':('Other income','income','other'),
 '5100':('Salary and earnings expense','expense','workforce'), '5110':('Reimbursement expense','expense','workforce'),
 '5200':('Operating expenses','expense','other'), '5300':('Payment gateway expenses','expense','other'),
 '5400':('Depreciation expense','expense','other'), '5500':('Interest expense','expense','other'), '5600':('Income tax expense','expense','other')}
CONTROL={'1120','1200','1210','1220','2200','2300','2310','2400','2410','1130','2100','2220'}

def line(account, debit=0, credit=0, party=None):
    return dict(account=account,debit=debit,credit=credit,party=party)

def post(c, source, key, dt, entries, actor, memo, flow='operating', reversal_of=None):
    dt=iso(dt)
    cutoff=by_ref(c,'migration_cutoff','opening')
    if cutoff and dt<=cutoff['date']:raise Invalid('Posting on/before migrated opening cutoff would duplicate opening balances.')
    if any(x['ref']>=dt[:7] for x in all_of(c,'period_lock')):raise Invalid('Accounting history is frozen through this period.')
    if by_ref(c,'journal',key):raise Invalid('Journal source already posted.')
    if flow not in ('operating','investing','financing','transfer'):raise Invalid('Invalid cash flow classification.')
    entries=[x for x in entries if x.get('debit') or x.get('credit')]
    if len(entries)<2 or len(entries)>100:raise Invalid('A journal requires 2–100 nonzero lines.')
    for x in entries:
        if x.get('account') not in CHART:raise Invalid('Unknown account.')
        a,b=x.get('debit'),x.get('credit')
        if type(a)!=int or type(b)!=int or a<0 or b<0 or (a>0)==(b>0):raise Invalid('A journal line needs a positive debit or credit, not both.')
        if x['account'] in ('1200','2200','1210','2400','2100','2220') and not x.get('party'):raise Invalid('Control account requires counterparty.')
    total=sum(x['debit'] for x in entries)
    if total!=sum(x['credit'] for x in entries):raise Invalid('Unbalanced journal.')
    if flow=='transfer' and sum(x['debit']-x['credit'] for x in entries if CHART[x['account']][2]=='cash')!=0:raise Invalid('Transfer must net to zero across cash accounts.')
    j=add(c,'journal',dict(source=source,date=dt,lines=entries,total=total,actor=actor,memo=clean(memo,600),flow=flow,reversal_of=reversal_of),key)
    audit(c,actor,'journal.post',j['id']);return j

def invoice(c, inv, actor):
    return post(c,'invoice','invoice:'+inv['id'],inv['issue_date'],[line('1200',inv['gross'],party=inv['client_id']),line('2200',credit=inv['base'],party=inv['client_id']),line('2300',credit=inv['gst'],party=inv['client_id'])],actor,inv['ref']+' / billed, recognition pending')

def payment(c,p,inv,actor):
    account={'cash':'1110','razorpay':'1130'}.get(p['mode'],'1120')
    return post(c,'receipt','receipt:'+p['id'],p['received_date'],[line(account,p['amount']),line('1210',p['tds'],party=inv['client_id']),line('1200',credit=p['amount']+p['tds'],party=inv['client_id'])],actor,inv['ref']+' / '+p['reference'])

def payroll_accrual(c,p,actor,dt):
    return post(c,'payroll','payroll:'+p['id'],dt,[line('5100',p['gross']+p['earnings']),line('5110',p['reimbursements']),line('2400',credit=p['net'],party=p['employee_id']),line('2410',credit=p['deductions'])],actor,'Approved payroll '+p['period']+' / '+p['employee_name'])

def payroll_paid(c,p,actor,dt):
    if not p['net']:return
    return post(c,'salary_payment','salary_payment:'+p['id'],dt,[line('2400',p['net'],party=p['employee_id']),line('1120',credit=p['net'])],actor,'Salary disbursement '+p['period'])

def expense(c,p,actor):
    return post(c,'expense','expense:'+p['id'],p['date'],[line('5200',p['amount']),line('1120',credit=p['amount'])],actor,p['description'])

def recognise(c,inv,amount,dt,evidence,actor,key):
    if inv['status']!='issued' or not by_ref(c,'journal','invoice:'+inv['id']):raise Invalid('Recognise only posted invoices.')
    if dt<inv['issue_date']:raise Invalid('Recognition before invoice requires a separate accrued revenue workflow.')
    # reference association is by immutable source prefix, not editable metadata
    recognised=sum(x['total'] for x in all_of(c,'journal') if x['ref'].startswith('recognition:'+inv['id']+':'))
    credits=[x for x in all_of(c,'credit_note') if x['invoice_id']==inv['id']]
    if any(x['date']>dt for x in credits):raise Invalid('Recognition cannot predate the latest credit note.')
    if amount<=0 or amount+recognised+sum(x['deferred_reversal'] for x in credits)>inv['base']:raise Invalid('Recognition exceeds remaining deferred fee.')
    return post(c,'recognition','recognition:'+inv['id']+':'+key,dt,[line('2200',amount,party=inv['client_id']),line('4100',credit=amount,party=inv['client_id'])],actor,evidence)

def statements(c,start,end):
    start,end=iso(start),iso(end)
    if start>end:raise Invalid('Invalid reporting period.')
    journals=sorted((j for j in all_of(c,'journal') if j['date']<=end),key=lambda x:(x['date'],x['ref']))
    opening=defaultdict(int);period=defaultdict(int);debits=defaultdict(int);credits=defaultdict(int);cash=defaultdict(int);client_rev=defaultdict(int);client_ar=defaultdict(int)
    for j in journals:
        for l in j['lines']:
            a=l['account'];net=l['debit']-l['credit'];current=j['date']>=start and j['source']!='migration_opening'
            (period if current else opening)[a]+=net
            if current:
                debits[a]+=l['debit'];credits[a]+=l['credit']
                if CHART[a][2]=='cash':cash[j['flow']]+=net
                if a=='4100':client_rev[l.get('party')]-=net
            if a=='1200':client_ar[l['party']]+=net
    rows=[dict(account=a,name=v[0],type=v[1],opening=opening[a],debits=debits[a],credits=credits[a],closing=opening[a]+period[a]) for a,v in CHART.items()]
    income=-sum(period[a] for a,v in CHART.items() if v[1]=='income');expense=sum(period[a] for a,v in CHART.items() if v[1]=='expense');profit=income-expense
    assets=sum(x['closing'] for x in rows if x['type']=='asset');liabilities=-sum(x['closing'] for x in rows if x['type']=='liability');equity=-sum(x['closing'] for x in rows if x['type'] in ('equity','income','expense'))
    opening_cash=sum(opening[a] for a,v in CHART.items() if v[2]=='cash');closing_cash=opening_cash+sum(cash.values())
    exceptions=['Opening balances and statutory policies require verified migration; this is provisional management reporting.']
    cutoff=by_ref(c,'migration_cutoff','opening')
    if cutoff and start<=cutoff['date']:exceptions.append('Report begins before the migrated opening cutoff; earlier activity is not reconstructed.')
    if opening['1120']+period['1120']:exceptions.append('Unmapped bank movements remain; cleared bank balance and cash forecast are not verified.')
    if opening['2410']+period['2410']:exceptions.append('Payroll deductions require statutory classification.')
    missing=[x['ref'] for x in all_of(c,'invoice') if x['status']=='issued' and x['issue_date']<=end and not by_ref(c,'journal','invoice:'+x['id'])]
    if missing:exceptions.append('Legacy invoices without postings: '+', '.join(missing))
    return dict(start=start,end=end,trial_balance=rows,journals=[j for j in journals if j['date']>=start],pnl=dict(income=income,expenses=expense,profit=profit),balance_sheet=dict(assets=assets,liabilities=liabilities,equity=equity,balanced=assets==liabilities+equity),cash_flow=dict(opening=opening_cash,operating=cash['operating'],investing=cash['investing'],financing=cash['financing'],closing=closing_cash,unmapped=opening['1120']+period['1120']),client_revenue=dict(client_rev),client_ar=dict(client_ar),exceptions=exceptions,status='provisional',debits=sum(debits.values()),credits=sum(credits.values()))
