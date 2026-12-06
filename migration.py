"""R06 controlled historical migration. Staging never posts or sends mail.
An explicit commit revalidates every row in one serialized transaction. Original evidence
is retained; imports are not retroactively issued documents or statutory verification.
"""
import csv,hashlib,io,json,zipfile,re
from collections import defaultdict
from datetime import date,datetime,timezone
from decimal import Decimal
from pathlib import Path
from fastapi import Request,HTTPException,UploadFile,File
from fastapi.responses import Response
from pypdf import PdfReader
from sqlalchemy.exc import IntegrityError
from engine import Invalid,clean,iso,money,rate,email,bounds_int,month_date
from store import tx,all_of,by_id,by_ref,add,save,audit,blob,get_blob
import books,projects,operations

# Canonical import workbook. Values in currency columns are decimal INR, never paise.
SCHEMA={
 'clients':'external_id existing_id name email contract_ref evidence_json base gst_rate tds_rate tax_basis start end frequency months billing_day due_days description address gstin place_of_supply gst_type sac',
 'employees':'external_id existing_id name email contract_ref evidence_json gross start',
 'vendors':'external_id existing_id name email legal_reference',
 'projects':'external_id code name client_key start end status member_keys description',
 'tasks':'external_id project_key parent_key code title employee_key start due priority status estimate_minutes description',
 'cost_rates':'external_id employee_key month hourly_cost capacity_minutes basis',
 'attendance':'external_id employee_key start_at end_at source_ref note',
 'timesheets':'external_id employee_key task_key date start_min end_min break_minutes report review_status historical_billable_minutes source_ref',
 'opening_balances':'external_id date source_ref lines_json',
 'invoices':'external_id client_key invoice_ref period issue_date due_date description base gst expected_tds source_ref',
 'payments':'external_id invoice_key reference received_date mode amount tds source_ref receipt_ref receipt_source_ref',
 'recognition':'external_id invoice_key date amount source_ref note',
 'vendor_bills':'external_id vendor_key reference date due_date amount description source_ref',
 'vendor_payments':'external_id bill_key reference date amount source_ref',
 'expenses':'external_id vendor date amount description reference source_ref',
 'payroll':'external_id employee_key period accounting_date gross earnings deductions reimbursements status paid_date payment_reference payslip_ref source_ref payslip_source_ref',
 'bank_transactions':'external_id date reference credit debit description source_ref',
 'journal_entries':'external_id date reference memo flow lines_json source_ref',
 'tax_evidence':'external_id invoice_key kind date period amount reference source_ref',
}
SCHEMA={k:v.split() for k,v in SCHEMA.items()}
KIND={'clients':'client','employees':'employee','vendors':'vendor','projects':'project','tasks':'task','cost_rates':'cost_rate','attendance':'attendance','timesheets':'timesheet','opening_balances':'journal','invoices':'invoice','payments':'payment','recognition':'journal','vendor_bills':'vendor_bill','vendor_payments':'vendor_payment','expenses':'expense','payroll':'payroll','bank_transactions':'bank_line','journal_entries':'journal','tax_evidence':'tax_evidence'}
HELP={
 'clients':'Existing client: external_id + existing_id (UUID), optional matching email. New client: original signed contract and verified clause JSON required. months is semicolon-separated YYYY-MM; no invitations or automatic issuance.',
 'employees':'Existing employee: external_id + existing_id. New employee: signed employment agreement and verified party/salary/duration clauses. gross = monthly INR.',
 'vendors':'Existing vendor: existing_id. New vendor: name, email, legal_reference.',
 'projects':'Use client_key external ID (blank = internal); member_keys semicolon-separated employee external IDs. Status planned/active/on_hold. Completed projects close after tasks are reviewed.',
 'tasks':'Use project_key and optional parent_key (top-level task external ID). Parent rows are processed first. employee_key optional; must be project member. Status todo/in_progress/blocked/review/done/cancelled; parent completion is checked.',
 'cost_rates':'Approved monthly loaded rate and capacity minutes. No statutory salary computation.',
 'attendance':'Completed historical sessions only. start_at/end_at ISO 8601 with timezone, e.g. 2026-10-01T09:00:00+05:30. Evidence PDF required. No invented GPS.',
 'timesheets':'Historical work only, date YYYY-MM-DD, start/end in minutes since midnight, optional task_key. review_status approved or submitted. Historical billable minutes are analytics-only, never invoiced again.',
 'opening_balances':'Optional ONE opening journal before all imported accounting history; only non-control balance sheet accounts. lines_json example: [{"account":"1100","debit":"1000","credit":"0"},{"account":"3100","debit":"0","credit":"1000"}]. Use reviewed source PDF; no double counting of detailed history.',
 'invoices':'Original issued invoice PDF, unique original invoice_ref. Exact recorded base, GST and expected TDS in INR (not computed tax rules); no reissuance. period YYYY-MM for recurring. Historical imported invoice starts deferred until recognition is separately evidenced.',
 'payments':'Original cleared funds evidence PDF. Mode bank/cash/upi/cheque. Withholding must be supported and within recorded expected amount. Optional original receipt_ref AND receipt_source_ref; no new receipts or email.',
 'recognition':'Reviewed earned revenue against imported/posted invoice; source PDF and note required. Cannot exceed remaining deferred value.',
 'vendor_bills':'Non-tax historical vendor bills only (amount excludes unsupported tax treatment). Source PDF and unique vendor bill reference. Tax-bearing bills need separate review.',
 'vendor_payments':'Actual past vendor disbursement, source PDF. Allocated against bill_key; bank movements remain unmapped until reconciled.',
 'expenses':'Historical non-tax cash/bank expense paid via bank clearing (not an additional posting for a vendor bill). Source PDF.',
 'payroll':'Historical approved or paid payroll, explicit amounts from source evidence; for paid use payment_reference, paid_date and optional original payslip_ref/source. Statutory deductions stay unclassified until CA review.',
 'bank_transactions':'Statement evidence only, no cash posting. credit/debit in INR; exactly one positive, other zero. Matches via Treasury workspace.',
 'journal_entries':'Non-control historical journal entries only; no double posting of operational data. flow operating/investing/financing/transfer. lines_json same format as opening balances. Evidence required.',
 'tax_evidence':'GST/TDS historical supporting PDF; status submitted for review, never assumed filed/matched. Amount must be positive.'
}
MAX_ROWS=1500
MAX_FILE=8*1024*1024

def fingerprint(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def split(v):return [x.strip() for x in (v or '').split(';') if x.strip()]
def source(c,ref):
    ref=clean(ref or '',180);x=by_ref(c,'migration_evidence',ref.casefold()) or by_id(c,'migration_evidence',ref)
    if not x or x.get('purpose')!='evidence':raise Invalid('Missing evidence PDF: '+ref)
    return x

def contract(c,ref):
    ref=clean(ref or '',180);x=by_id(c,'contract',ref) or by_ref(c,'contract',ref)
    if not x:
        ev=by_ref(c,'migration_evidence',ref.casefold())
        if ev and ev.get('purpose')=='contract':x=by_id(c,'contract',ev['contract_id'])
    if not x:raise Invalid('Upload original signed agreement first: '+ref)
    return x

def resolve(c,kind,key,optional=False):
    if not key and optional:return None
    key=clean(key or '',160);m=by_ref(c,'migration_key',kind+':'+key.casefold());r=by_id(c,kind,m['record_id']) if m else by_id(c,kind,key)
    if not r and kind in ('client','employee'):
        matches=[x for x in all_of(c,kind) if x['email'].casefold()==key.casefold()]
        if len(matches)==1:r=matches[0]
    if not r and kind in ('project','vendor','invoice'):r=by_ref(c,kind,key.casefold() if kind!='invoice' else key)
    if not r:raise Invalid('Unmapped '+kind+' key: '+key)
    return r

def parsed_json(value,label):
    try:return json.loads(value)
    except (TypeError,ValueError):raise Invalid('Invalid '+label+' JSON.')

def actual(v,now):
    dt=iso(v)
    if dt>now:raise Invalid('Historical event cannot be in the future.')
    return dt

def number(v,default='0'):return money(v if v not in (None,'') else default)
def positive(v):
    n=money(v)
    if not n:raise Invalid('Amount must be positive.')
    return n

def uniq(c,k,key):
    if by_ref(c,k,key):raise Invalid('Duplicate existing '+k+' reference: '+key)

def lines(value,opening=False):
    data=parsed_json(value,'journal lines')
    if not isinstance(data,list) or not 2<=len(data)<=100:raise Invalid('Journal requires 2–100 lines.')
    result=[]
    for x in data:
        if not isinstance(x,dict) or set(x)-{'account','debit','credit'}:raise Invalid('Journal lines require account, debit and credit only.')
        code=str(x.get('account',''))
        if code not in books.CHART or code in books.CONTROL:raise Invalid('Use the operational importer for control accounts: '+code)
        if opening and books.CHART[code][1] not in ('asset','liability','equity'):raise Invalid('Opening balance requires balance sheet accounts only.')
        result.append(books.line(code,number(x.get('debit')),number(x.get('credit'))))
    return result

def evidence_fields(e):return {'migration_source_id':e['id'],'migration_source_sha':e['sha'],'historical_import':True}

def process_row(a,c,kind,d,who):
    now=a.today().isoformat();external=clean(d.get('external_id',''),120);k=KIND[kind];mkey=(kind if k=='journal' else k)+':'+external.casefold();sha=fingerprint(d);old=by_ref(c,'migration_key',mkey)
    if old:
        if old['sha']!=sha:raise Invalid('External ID already migrated with different data; use a reviewed correction, not overwrite.')
        return 'skipped',old['record_id']
    def rel(kind,key,optional=False):return resolve(c,kind,d.get(key,''),optional)
    def val(key,default=''):return d.get(key) or default
    def src(key='source_ref'):return source(c,val(key))
    def hist(key):return actual(val(key),now)
    def num(key,default='0'):return number(val(key,default))
    def txt(key,limit=240,required=True):return clean(val(key),limit,required)
    row=None
    if kind in ('clients','employees','vendors') and val('existing_id'):
        row=by_id(c,k,val('existing_id'))
        if not row:raise Invalid('Existing ID not found.')
        if val('email') and email(val('email'))!=row.get('email'):raise Invalid('Email conflicts with existing record.')
        if any(v for f,v in d.items() if f not in ('external_id','existing_id','email')):raise Invalid('Linking an existing record may not change its fields; use existing ID and optional email only.')
    elif kind in ('clients','employees'):
        doc=contract(c,val('contract_ref'));ev=parsed_json(val('evidence_json'),'contract evidence')
        if kind=='clients':
            payload={**d,'contract_id':doc['id'],'evidence':ev,'approved':True,'months':split(val('months')),'gst_rate':val('gst_rate'),'tds_rate':val('tds_rate')}
            row=a.create_client_record(c,payload,who)
            # No automatic issuance or scheduler drafts until explicit migration activation.
            row.update(migration_hold=True,historical_import=True);save(c,'client',row)
        else:
            row=a.create_employee_record(c,{**d,'contract_id':doc['id'],'evidence':ev,'approved':True},who);row['historical_import']=True;save(c,'employee',row)
    elif kind=='vendors':
        ref='migration:'+external.casefold();uniq(c,'vendor',ref);addr=email(val('email'))
        if any(v['email']==addr for v in all_of(c,'vendor')):raise Invalid('Vendor email already exists; link existing ID instead.')
        row=add(c,'vendor',dict(name=txt('name',160),email=addr,legal_reference=txt('legal_reference',300),status='active',historical_import=True),ref)
    elif kind=='projects':
        client=rel('client','client_key',True);member_ids=[resolve(c,'employee',key)['id'] for key in split(val('member_keys'))]
        row=projects.create_project(c,{**d,'client_id':client['id'] if client else None,'member_ids':member_ids,'status':val('status','planned')},who)
    elif kind=='tasks':
        p=rel('project','project_key');parent=rel('task','parent_key',True);emp=rel('employee','employee_key',True)
        requested=val('status','todo')
        # Close top-level tasks only after all children have been imported and reviewed.
        row=projects.create_task(c,{**d,'project_id':p['id'],'parent_id':parent['id'] if parent else None,'employee_id':emp['id'] if emp else None,'priority':val('priority','normal'),'status':requested if parent or requested not in ('done','cancelled') else 'review','estimate_minutes':val('estimate_minutes','0')},who,imported=True)
        if not parent and requested in ('done','cancelled'):row['migration_requested_status']=requested;save(c,'task',row)
    elif kind=='cost_rates':
        e=rel('employee','employee_key');month=txt('month',7);month_date(month,1);key=e['id']+':'+month;uniq(c,k,key);row=add(c,k,dict(employee_id=e['id'],month=month,hourly_cost=positive(val('hourly_cost')),capacity_minutes=bounds_int(val('capacity_minutes'),1,44640),basis=txt('basis',500),approved_by=who,historical_import=True),key)
    elif kind=='attendance':
        e=rel('employee','employee_key');evidence=src();st,en=None,None
        try:
            st=datetime.fromisoformat(val('start_at').replace('Z','+00:00'));en=datetime.fromisoformat(val('end_at').replace('Z','+00:00'))
            if not st.tzinfo or not en.tzinfo:raise ValueError()
        except (ValueError,TypeError):raise Invalid('Use timezone-aware ISO timestamps for historical attendance.')
        from zoneinfo import ZoneInfo
        import os
        tz=ZoneInfo(os.getenv('TZ_NAME','Asia/Kolkata'));elapsed=int((en-st).total_seconds())
        if elapsed<=0 or elapsed>48*3600 or en>datetime.now(timezone.utc) or en.astimezone(tz).date().isoformat()>now or st.astimezone(tz).date().isoformat()<e['start']:raise Invalid('Attendance interval must be completed, within employment and no longer than 48 hours.')
        for x in all_of(c,'attendance'):
            if x['employee_id']==e['id'] and datetime.fromisoformat(x['start'])<en and (not x.get('end') or datetime.fromisoformat(x['end'])>st):raise Invalid('Attendance overlaps an existing session.')
        row=add(c,k,dict(employee_id=e['id'],start=st.astimezone(timezone.utc).isoformat(),end=en.astimezone(timezone.utc).isoformat(),elapsed_seconds=elapsed,status='closed',in_location=None,out_location=None,source='historical_import',note=txt('note',600),**evidence_fields(evidence)))
    elif kind=='timesheets':
        import studio
        studio.enforce(c,'timesheet',{'task_id':val('task_key'),'assignment_id':None})
        e=rel('employee','employee_key');t=rel('task','task_key',True);evidence=src();dt=hist('date');start=bounds_int(val('start_min'),0,1439);end=bounds_int(val('end_min'),1,1440);br=bounds_int(val('break_minutes','0'),0,1439);mins=end-start-br
        if mins<=0 or dt<e['start']:raise Invalid('Invalid historical work interval.')
        if any(x['employee_id']==e['id'] and x['date']==dt and x['status']!='rejected' and x['start_min']<end and x['end_min']>start for x in all_of(c,k)):raise Invalid('Overlapping timesheet.')
        p=None
        if t:
            p=by_id(c,'project',t['project_id'])
            if t['employee_id']!=e['id'] or e['id'] not in p['member_ids'] or not p['start']<=dt<=p['end'] or dt<t['start']:raise Invalid('Historical task and employee/date do not match.')
        state=val('review_status','submitted');bill=bounds_int(val('historical_billable_minutes','0'),0,mins)
        if state not in ('submitted','approved') or (bill and state!='approved') or (bill and not p):raise Invalid('Historical billable minutes require approved project work.')
        cr=by_ref(c,'cost_rate',e['id']+':'+dt[:7]);row=add(c,k,dict(employee_id=e['id'],employee_name=e['name'],assignment_id=None,plan_id=None,client_id=p['client_id'] if p else None,client_name=p['client_name'] if p else 'Internal',project_id=p['id'] if p else None,task_id=t['id'] if t else None,date=dt,start_min=start,end_min=end,break_minutes=br,minutes=mins,billable_minutes=bill,report=txt('report',1200),status=state,submitted_at=operations.stamp(),invoice_id=None,allocated_cost=operations.rounded(cr['hourly_cost'],mins) if cr and state=='approved' else None,cost_rate_id=cr['id'] if cr else None,review_note='Imported historical work; not eligible for new billing',**evidence_fields(evidence)))
    elif kind=='opening_balances':
        ev=src();dt=hist('date')
        if all_of(c,'journal'):raise Invalid('Opening balances require an empty ledger; import before detailed history, never on top of existing postings.')
        row=books.post(c,'migration_opening','migration_opening:'+external.casefold(),dt,lines(val('lines_json'),True),who,'Reviewed opening balances / '+ev['ref'],'financing');add(c,'migration_cutoff',{'date':dt,'journal_id':row['id'],'source_id':ev['id']},'opening')
    elif kind=='invoices':
        cl=rel('client','client_key');ev=src();dt=hist('issue_date');due=iso(val('due_date'));base=positive(val('base'));gst=num('gst');tds=num('expected_tds');ref=txt('invoice_ref',150);period=txt('period',70)
        if due<dt or tds>base or any(i['ref'].casefold()==ref.casefold() for i in all_of(c,k)):raise Invalid('Invalid dates/withholding or duplicate invoice number.')
        if not cl['start']<=dt<=cl['end']:raise Invalid('Historical invoice outside verified agreement; review historical contract version first.')
        if any(x.get('pdf_id')==ev['blob_id'] for x in all_of(c,k)):raise Invalid('Original invoice PDF is already linked to another invoice.')
        key=None
        if cl['frequency']=='recurring':
            if period not in cl['months']:raise Invalid('Historical invoice period is not an approved recurring occurrence.')
            key=cl['id']+':'+period
        elif cl['frequency']=='once':key=cl['id']+':'+('once:'+cl['contract_id'] if cl.get('contract_versioned') else 'once')
        elif cl['frequency']=='milestone':key=cl['id']+':'+period
        if key and by_ref(c,'occurrence',key):raise Invalid('Billing occurrence already exists; reconcile the original instead.')
        if cl['frequency']=='advanced' and not cl.get('migration_hold'):raise Invalid('Existing advanced agreement requires manual source-item reconciliation before historical invoice import.')
        gross=base+gst;row=add(c,k,dict(client_id=cl['id'],client_name=cl['name'],contract_id=cl['contract_id'],contract_sha=cl['contract_sha'],period=period,issue_date=dt,due_date=due,description=txt('description',600),status='issued',received=0,confirmed_tds=0,balance=gross,expected_balance=gross-tds,deferred=False,pdf_id=ev['blob_id'],base=base,gst=gst,gross=gross,expected_tds=tds,expected_net=gross-tds,**evidence_fields(ev)),ref);books.invoice(c,row,who)
        if key:add(c,'occurrence',{'invoice_id':row['id']},key)
    elif kind=='payments':
        inv=rel('invoice','invoice_key');ev=src();dt=hist('received_date');amt=positive(val('amount'));tds=num('tds');mode=val('mode');reference=txt('reference',150);key=mode+':'+reference.casefold()
        if inv['status']!='issued' or dt<inv['issue_date'] or mode not in ('bank','cash','upi','cheque') or amt+tds>inv['balance'] or inv['confirmed_tds']+tds>inv['expected_tds']:raise Invalid('Payment exceeds receivable/withholding, predates invoice, or uses unsupported mode.')
        if any(x['invoice_id']==inv['id'] for x in all_of(c,'credit_note')):raise Invalid('Adjusted invoices require dedicated allocation review.')
        uniq(c,k,key);receipt_ref=val('receipt_ref');receipt_src=val('receipt_source_ref');pdf=None
        if bool(receipt_ref)!=bool(receipt_src):raise Invalid('Provide both original receipt reference and PDF or neither.')
        if receipt_ref:
            receipt_ref=clean(receipt_ref,150);uniq(c,'receipt',receipt_ref);pdf=source(c,receipt_src)['blob_id']
            if any(x.get('pdf_id')==pdf for x in all_of(c,'receipt')):raise Invalid('Original receipt PDF is already assigned.')
        row=add(c,k,dict(invoice_id=inv['id'],invoice_ref=inv['ref'],client_name=inv['client_name'],amount=amt,tds=tds,received_date=dt,mode=mode,reference=reference,status='confirmed',pdf_id=pdf,receipt_ref=receipt_ref or None,confirmed_by=who,note='Imported cleared funds; original source reviewed',**evidence_fields(ev)),key);books.payment(c,row,inv,who);inv['received']+=amt;inv['confirmed_tds']+=tds;inv['balance']-=amt+tds;inv['expected_balance']=min(inv['balance'],max(0,inv['expected_net']-inv['received']));save(c,'invoice',inv)
        if receipt_ref:add(c,'receipt',dict(payment_id=row['id'],pdf_id=pdf,amount=amt,historical_import=True),receipt_ref)
    elif kind=='recognition':
        inv=rel('invoice','invoice_key');ev=src();row=books.recognise(c,inv,positive(val('amount')),hist('date'),txt('note',450)+' / evidence '+ev['ref'][:100],who,'migration-'+external.casefold())
    elif kind=='vendor_bills':
        v=rel('vendor','vendor_key');ev=src();dt=hist('date');due=iso(val('due_date'));amt=positive(val('amount'));ref=txt('reference',100);key=v['id']+':'+ref.casefold();uniq(c,k,key)
        if due<dt:raise Invalid('Due date precedes vendor bill.')
        row=add(c,k,dict(vendor_id=v['id'],vendor_name=v['name'],reference=ref,date=dt,due_date=due,amount=amt,balance=amt,description=txt('description',500),evidence=ev['ref'],tax_treatment='verified_no_gst_tds',status='open',**evidence_fields(ev)),key);books.post(c,'vendor_bill','vendor_bill:'+row['id'],dt,[books.line('5200',amt),books.line('2100',credit=amt,party=v['id'])],who,'Reviewed historical vendor bill '+ref)
    elif kind=='vendor_payments':
        bill=rel('vendor_bill','bill_key');ev=src();dt=hist('date');amt=positive(val('amount'));ref=txt('reference',150);uniq(c,k,ref.casefold())
        if dt<bill['date'] or amt>bill['balance']:raise Invalid('Payment exceeds open payable or predates bill.')
        row=add(c,k,dict(bill_id=bill['id'],vendor_id=bill['vendor_id'],amount=amt,date=dt,reference=ref,evidence=ev['ref'],**evidence_fields(ev)),ref.casefold());books.post(c,'vendor_payment','vendor_payment:'+row['id'],dt,[books.line('2100',amt,party=bill['vendor_id']),books.line('1120',credit=amt)],who,'Historical vendor disbursement '+ref);bill['balance']-=amt;bill['status']='paid' if not bill['balance'] else 'partial';save(c,'vendor_bill',bill)
    elif kind=='expenses':
        ev=src();dt=hist('date');ref=txt('reference',150)
        if any(x.get('reference','').casefold()==ref.casefold() for x in all_of(c,k)):raise Invalid('Expense reference already exists.')
        row=add(c,k,dict(date=dt,vendor=txt('vendor'),amount=positive(val('amount')),description=txt('description',500),reference=ref,**evidence_fields(ev)));books.expense(c,row,who)
    elif kind=='payroll':
        e=rel('employee','employee_key');ev=src();period=txt('period',7);month_date(period,1);dt=hist('accounting_date');state=val('status');key=e['id']+':'+period;uniq(c,k,key)
        if period<e['start'][:7] or period>now[:7] or dt<e['start'] or state not in ('approved','paid'):raise Invalid('Invalid historical payroll period/status.')
        gross=positive(val('gross'));earn=num('earnings');ded=num('deductions');reim=num('reimbursements');net=gross+earn+reim-ded
        if net<0:raise Invalid('Deductions exceed compensation.')
        row=add(c,k,dict(employee_id=e['id'],employee_name=e['name'],period=period,gross=gross,earnings=earn,deductions=ded,reimbursements=reim,net=net,reason='Historical approved salary / '+ev['ref'],status=state,accounting_date=dt,pdf_id=None,**evidence_fields(ev)),key);books.payroll_accrual(c,row,who,dt)
        if state=='paid':
            pd=hist('paid_date');ref=txt('payment_reference',150);slip=val('payslip_ref');ps=val('payslip_source_ref')
            if pd<dt or bool(slip)!=bool(ps) or any(x.get('reference','').casefold()==ref.casefold() for x in all_of(c,k)):raise Invalid('Invalid or duplicate salary disbursement / payslip reference.')
            books.payroll_paid(c,row,who,pd);pdf=None
            if slip:
                slip=clean(slip,150);uniq(c,'payslip',slip);pdf=source(c,ps)['blob_id'];add(c,'payslip',dict(payroll_id=row['id'],pdf_id=pdf,historical_import=True),slip)
            row.update(paid_date=pd,reference=ref,payslip_ref=slip or None,pdf_id=pdf);save(c,k,row)
    elif kind=='bank_transactions':
        ev=src();dt=hist('date');ref=txt('reference',150);key=ref.casefold();cr=num('credit');dr=num('debit');desc=txt('description',500,False)
        if (cr>0)==(dr>0):raise Invalid('Exactly one bank credit/debit must be positive.')
        if any(x['ref']>=dt[:7] for x in all_of(c,'period_lock')):raise Invalid('New bank evidence falls within frozen history.')
        if by_ref(c,'bank_line',key) or by_ref(c,'bank_reference',key):raise Invalid('Bank reference already exists; review existing movement.')
        cutoff=by_ref(c,'migration_cutoff','opening')
        if cutoff and dt<=cutoff['date']:raise Invalid('Bank movement on/before opening cutoff may duplicate opening balance.')
        row=add(c,k,dict(date=dt,reference=ref,net=cr-dr,description=desc,account='1100',batch_id='historical_migration',status='unmatched',posting_id=None,**evidence_fields(ev)),key)
    elif kind=='journal_entries':
        ev=src();ref=txt('reference',150);dt=hist('date');flow=val('flow','operating');row=books.post(c,'migration_journal','migration_journal:'+ref.casefold(),dt,lines(val('lines_json')),who,txt('memo',450)+' / evidence '+ev['ref'][:100],flow)
    elif kind=='tax_evidence':
        inv=rel('invoice','invoice_key');ev=src();dt=hist('date');period=txt('period',7);month_date(period,1);tax=val('kind');amt=positive(val('amount'))
        if tax not in ('gst','tds') or dt<inv['issue_date'] or period>now[:7]:raise Invalid('Invalid tax type/date or period.')
        key=inv['id']+':'+tax+':'+ev['sha'];uniq(c,k,key);row=add(c,k,dict(invoice_id=inv['id'],invoice_ref=inv['ref'],client_id=inv['client_id'],kind=tax,amount=amt,date=dt,period=period,reference=txt('reference',180),blob_id=ev['blob_id'],sha=ev['sha'],status='submitted',submitted_by=who,customer_submitted=False,**evidence_fields(ev)),key)
    if not row:raise Invalid('Unsupported migration row.')
    add(c,'migration_key',dict(kind=k,external_id=external,record_id=row['id'],sha=sha,source_ref=val('source_ref')),mkey);audit(c,who,'migration.'+kind,row['id']);return 'linked' if val('existing_id') and kind in ('clients','employees','vendors') else 'created',row['id']

def text_value(v):
    if v is None:return ''
    if isinstance(v,datetime):return v.isoformat() if v.hour or v.minute or v.second else v.date().isoformat()
    if isinstance(v,date):return v.isoformat()
    if isinstance(v,bool):raise Invalid('Use explicit text values, not boolean cells.')
    if not isinstance(v,(str,int,float,Decimal)):raise Invalid('Unsupported workbook cell type.')
    if isinstance(v,float) and v.is_integer():return str(int(v))
    return clean(str(v),20000,False)

def parse_rows(kind,header,rows):
    header=[text_value(v) for v in header]
    while header and not header[-1]:header.pop()
    if not header or 'external_id' not in header or len(header)!=len(set(header)) or any(h not in SCHEMA[kind] for h in header):raise Invalid('Invalid columns for '+kind+'; use canonical template headers.')
    out=[]
    for index,values in enumerate(rows,2):
        if index>MAX_ROWS+2:raise Invalid('Sheet exceeds row limit.')
        values=[text_value(x) for x in values]
        if not any(values):continue
        if any(values[len(header):]):raise Invalid('Data beyond header in '+kind+' row '+str(index))
        vals=values[:len(header)]+['']*max(0,len(header)-len(values));row={k:'' for k in SCHEMA[kind]};row.update(dict(zip(header,vals)));out.append({'row':index,'data':row})
    return out

def parse_file(name,raw,dataset=''):
    if len(raw)>MAX_FILE:raise Invalid('Upload file exceeds 8 MB.')
    out={}
    try:
        if name.lower().endswith('.xlsx'):
            from openpyxl import load_workbook
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if len(z.infolist())>200 or sum(x.file_size for x in z.infolist())>40*1024*1024 or any('vbaProject' in x.filename for x in z.infolist()):raise Invalid('Workbook expanded size or content not permitted.')
            wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
            try:
                for ws in wb:
                    if ws.title=='Guide':continue
                    if ws.title not in SCHEMA:raise Invalid('Unsupported sheet '+ws.title+'; use canonical workbook or upload original files for mapping.')
                    ws.reset_dimensions();cells=ws.iter_rows()
                    def values(row):
                        if any(cell.data_type in ('f','e') for cell in row):raise Invalid('Formula/error cells are not accepted; paste values only.')
                        if len(row)>40:raise Invalid('Workbook contains excessive columns.')
                        return [cell.value for cell in row]
                    first=next(cells,None)
                    if first is not None:out[ws.title]=parse_rows(ws.title,values(first),(values(row) for row in cells))
            finally:wb.close()
        elif name.lower().endswith('.csv'):
            if dataset not in SCHEMA:raise Invalid('Select the CSV dataset.')
            reader=csv.reader(io.StringIO(raw.decode('utf-8-sig')),strict=True);header=next(reader,None)
            if not header:raise Invalid('CSV file is empty.')
            out[dataset]=parse_rows(dataset,header,reader)
        else:raise Invalid('Upload XLSX or UTF-8 CSV.')
    except Invalid:raise
    except Exception:raise Invalid('Unable to parse the workbook/CSV. Use the provided template and plain values.')
    if not sum(map(len,out.values())) or sum(map(len,out.values()))>MAX_ROWS:raise Invalid('Use 1–1,500 non-empty rows per batch.')
    return {k:out[k] for k in SCHEMA if out.get(k)}

def legacy_rows(name,raw,sheet='',header_row=1,preview=False):
    """Bounded one-sheet read. Explicit field mapping, no guessed financial columns."""
    if len(raw)>MAX_FILE:raise Invalid('File exceeds 8 MB.')
    header_row=bounds_int(header_row,1,20)
    workbook=None
    try:
        if name.lower().endswith('.xlsx'):
            from openpyxl import load_workbook
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if len(z.infolist())>200 or sum(x.file_size for x in z.infolist())>40*1024*1024 or any('vbaProject' in x.filename for x in z.infolist()):raise Invalid('Workbook expanded size or content not permitted.')
            workbook=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False);sheets=workbook.sheetnames;sheet=sheet or sheets[0]
            if sheet not in sheets:raise Invalid('Unknown source sheet; specify its exact name.')
            ws=workbook[sheet];ws.reset_dimensions()
            def vals():
                for cells in ws.iter_rows():
                    if len(cells)>120:raise Invalid('Source sheet exceeds 120 columns.')
                    if any(c.data_type in ('f','e') for c in cells):raise Invalid('Formula/error cells are not accepted; paste values only.')
                    yield [text_value(c.value) for c in cells]
            iterator=iter(vals())
        elif name.lower().endswith('.csv'):
            sheets=[];sheet='';iterator=iter(csv.reader(io.StringIO(raw.decode('utf-8-sig')),strict=True))
        else:raise Invalid('Use XLSX or UTF-8 CSV.')
        for _ in range(header_row-1):next(iterator,None)
        header=next(iterator,None)
        if not header:raise Invalid('Selected header row is empty.')
        header=[text_value(v) for v in header]
        while header and not header[-1]:header.pop()
        if not header or len(header)>120 or any(not h for h in header) or len(set(header))!=len(header):raise Invalid('Header row must contain unique, non-empty column names.')
        rows=[]
        for rownum,values in enumerate(iterator,header_row+1):
            if rownum>header_row+MAX_ROWS:raise Invalid('Selected sheet exceeds 1,500 rows; split the file.')
            values=[text_value(v) for v in values]
            if not any(values):continue
            if any(values[len(header):]):raise Invalid('Data beyond source header at row '+str(rownum))
            rows.append({'row':rownum,'data':dict(zip(header,values[:len(header)]+['']*max(0,len(header)-len(values))))})
            if preview and len(rows)>=3:break
        return {'sheet':sheet,'sheets':sheets,'headers':header,'rows':rows}
    except Invalid:raise
    except Exception:raise Invalid('Unable to read source file. Check sheet name, header row and plain cell values.')
    finally:
        if workbook:workbook.close()

def mapped_file(name,raw,form):
    kind=form.get('dataset','')
    if kind not in SCHEMA:raise Invalid('Choose one destination dataset for mapped import.')
    mapping=parsed_json(form.get('mapping'),'column mapping')
    if not isinstance(mapping,dict) or any(k not in SCHEMA[kind] for k in mapping) or 'external_id' not in mapping:raise Invalid('Map the external ID and destination columns.')
    result=legacy_rows(name,raw,form.get('sheet',''),form.get('header_row','1'))
    for key,entry in mapping.items():
        if not isinstance(entry,dict) or len(entry)!=1:raise Invalid('Map each field to one source column or reviewed constant.')
        if 'column' in entry:
            if entry['column'] not in result['headers']:raise Invalid('Mapped source column missing: '+str(entry['column']))
        elif 'value' in entry:
            text_value(entry['value'])
            if key=='external_id':raise Invalid('External ID must map to an original stable source column.')
        else:raise Invalid('Invalid mapping.')
    rows=[]
    for item in result['rows']:
        row={k:'' for k in SCHEMA[kind]}
        for key,entry in mapping.items():row[key]=item['data'][entry['column']] if 'column' in entry else text_value(entry['value'])
        rows.append({'row':item['row'],'data':row})
    if not rows:raise Invalid('No source records in selected sheet.')
    return {kind:rows}

def run(a,c,rows,who,dry=True):
    outer=c.begin_nested() if dry else None;errors=[];results=defaultdict(lambda:{'created':0,'linked':0,'skipped':0});seen=set();task_close=[]
    try:
        for kind in SCHEMA:
            sequence=rows.get(kind,[])
            if kind=='tasks':sequence=sorted(sequence,key=lambda x:bool(x['data'].get('parent_key')))
            for item in sequence:
                d=item['data'];rowno=item['row'];key=(kind,d.get('external_id','').casefold())
                if key in seen:errors.append(dict(dataset=kind,row=rowno,external_id=d.get('external_id'),error='Repeated external ID in this batch.'));continue
                seen.add(key)
                try:
                    with c.begin_nested():
                        status,rid=process_row(a,c,kind,d,who)
                        if kind=='tasks' and status=='created' and not d.get('parent_key') and d.get('status') in ('done','cancelled'):task_close.append((rid,d['status'],rowno,d['external_id']))
                    results[kind][status]+=1
                except (Invalid,HTTPException,IntegrityError) as e:
                    err=e.detail if isinstance(e,HTTPException) else str(e) if isinstance(e,Invalid) else 'Database uniqueness constraint rejected this record.';errors.append(dict(dataset=kind,row=rowno,external_id=d.get('external_id'),error=err))
        for rid,target,rowno,external in task_close:
            try:
                with c.begin_nested():projects.task_update(c,rid,{'status':target,'note':'Reviewed historical task status'},who)
            except (Invalid,HTTPException) as e:errors.append(dict(dataset='tasks',row=rowno,external_id=external,error=str(e) if isinstance(e,Invalid) else e.detail))
        # Whole batch commits only if every validation passes; preview never commits domain records.
        if not errors:
            summary=books.statements(c,'1900-01-01',a.today().isoformat());ar=sum(x['balance'] for x in all_of(c,'invoice') if x['status']=='issued');ap=sum(x['balance'] for x in all_of(c,'vendor_bill'));tb={x['account']:x['closing'] for x in summary['trial_balance']};controls={'balanced':summary['balance_sheet']['balanced'] and summary['debits']==summary['credits'],'receivables':ar,'receivables_book':tb['1200'],'payables':ap,'payables_book':-tb['2100'],'cleared_cash':summary['cash_flow']['closing'],'unmapped_bank':tb['1120']}
            if not controls['balanced'] or ar!=tb['1200'] or ap!=-tb['2100']:errors.append(dict(dataset='controls',row=0,external_id='',error='Post-migration ledger/subledger controls do not reconcile.'))
        else:controls=None
        return {'counts':dict(results),'errors':errors,'controls':controls,'ready':not errors}
    finally:
        if outer is not None:outer.rollback()

def template_bytes():
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    wb=Workbook();guide=wb.active;guide.title='Guide';guide.append(['Hue Cycle / Migration intake','Instructions']);guide.append(['01 / Scope','Use a reviewed copy. All amounts INR; dates YYYY-MM-DD; stable external IDs unique per sheet. Empty sheets are ignored.']);guide.append(['02 / Evidence','Upload signed agreements and original supporting PDFs to Migration > Evidence first. Use the reference alias in this workbook. No real documents are included.']);guide.append(['03 / Mapping','Existing UUID or external ID keys; semicolon-separated project members. Excel formulas are rejected; paste values only.']);guide.append(['04 / Approval','Stage, correct exceptions, review controls, then explicitly commit. No automatic emails, receipts, tax filings or payments.']);guide.append(['05 / Cutoff','Opening balances only on empty books and prior to all detailed history. Do not import the same transaction as an invoice/payment and a journal.']);guide.append(['06 / Limits','1,500 rows per batch, 8 MB. Split large datasets by dependency. Imported records are not statutory certification.']);guide.append(['07 / Clause evidence','evidence_json example: {"party":{"page":1,"quote":"Exact words from signed contract"}}. Include every required field: clients party/fee/duration/billing; employees party/salary/duration. Use original quotes, not this example.']);guide.append(['08 / Existing sources','Existing invoices: preserve original invoice and receipt numbers. If only spreadsheets are available, collect source documents and reconcile before posting. Do not enter passwords or API keys.']);guide.append(['Dataset','Requirements'])
    for k,h in HELP.items():guide.append([k,h])
    guide.column_dimensions['A'].width=26;guide.column_dimensions['B'].width=105
    for i in range(2,guide.max_row+1):guide.row_dimensions[i].height=42;guide.cell(i,2).alignment=Alignment(wrap_text=True,vertical='center');guide.cell(i,1).font=Font(name='Calibri',size=11,bold=True,color='242628')
    for name,cols in SCHEMA.items():
        ws=wb.create_sheet(name);ws.append(cols);ws.auto_filter.ref='A1:'+get_column_letter(len(cols))+'1';ws.freeze_panes='B2'
        for i,col in enumerate(cols,1):
            ws.column_dimensions[get_column_letter(i)].width=max(18,min(42,len(col)+5)) if col not in ('description','report','evidence_json','lines_json','note','tax_basis','memo') else 46
            # Input cells formatted as text to preserve IDs, tax IDs and date strings.
            ws.column_dimensions[get_column_letter(i)].number_format='@';ws.column_dimensions[get_column_letter(i)].font=Font(name='Calibri',size=11,color='2C4CCF')
    for ws in wb:
        ws.sheet_view.showGridLines=False;ws.row_dimensions[1].height=28
        for cell in ws[1]:cell.fill=PatternFill('solid',fgColor='111214');cell.font=Font(name='Calibri',size=11,color='F7F7F3',bold=True);cell.alignment=Alignment(vertical='center',wrap_text=True)
    buf=io.BytesIO();wb.save(buf);return buf.getvalue()

def install(a):
    app=a.app
    def who(r):return a.get_actor(r)['email']
    @app.get('/api/migration')
    def state(r:Request):
        who(r)
        with tx() as c:return {'schema':SCHEMA,'help':HELP,'evidence':[{k:x.get(k) for k in ['id','ref','name','sha','purpose','contract_id']} for x in all_of(c,'migration_evidence')],'batches':[{k:x.get(k) for k in ['id','ref','name','sha','status','review','source','created_date','committed_at']} for x in all_of(c,'migration_batch')],'hold_clients':[{'id':x['id'],'name':x['name'],'email':x['email']} for x in all_of(c,'client') if x.get('migration_hold')]}
    @app.get('/api/migration/template.xlsx')
    def template(r:Request):
        who(r);return Response(template_bytes(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="Hue_Cycle_Migration_Template.xlsx"'})
    @app.post('/api/migration/evidence')
    async def evidence(r:Request,file:UploadFile=File(...)):
        actor=who(r);form=await r.form();name=clean(Path(file.filename or '').name,180);alias=clean(form.get('reference') or name,180);purpose=form.get('purpose','evidence');raw=await file.read(a.MAX_UPLOAD+1)
        if len(raw)>a.MAX_UPLOAD:raise Invalid('Evidence exceeds 10 MB.')
        sha=hashlib.sha256(raw).hexdigest();pages=None
        if purpose=='contract':pages=a.contract_pages(name,raw)
        elif purpose=='evidence':
            if not raw.startswith(b'%PDF'):raise Invalid('Financial and historical evidence must be original PDF.')
            try:
                reader=PdfReader(io.BytesIO(raw),strict=True)
                if reader.is_encrypted or not 1<=len(reader.pages)<=150:raise ValueError()
            except Exception:raise Invalid('Provide readable unencrypted PDF evidence.')
        else:raise Invalid('Unknown evidence purpose.')
        with tx() as c:
            old=by_ref(c,'migration_evidence',alias.casefold())
            if old:
                if old['sha']!=sha or old['purpose']!=purpose:raise Invalid('Evidence reference already bound to a different document.')
                return {k:old.get(k) for k in ['id','ref','name','sha','purpose','contract_id']}
            same=next((x for x in all_of(c,'migration_evidence') if x['sha']==sha and x['purpose']==purpose),None)
            if same:raise Invalid('Document already exists under reference '+same['ref']+'; reuse that reference.')
            doc=None
            if purpose=='contract':
                doc=by_ref(c,'contract',sha)
                if not doc:
                    bid=blob(c,name,'application/pdf' if name.lower().endswith('.pdf') else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',raw);doc=add(c,'contract',dict(name=name,sha=sha,blob_id=bid,pages=pages,status='review_required'),sha);audit(c,actor,'contract.upload',doc['id'])
                bid=doc['blob_id']
            else:bid=blob(c,name,'application/pdf',raw)
            row=add(c,'migration_evidence',dict(name=name,sha=sha,purpose=purpose,blob_id=bid,contract_id=doc['id'] if doc else None),alias.casefold());audit(c,actor,'migration.evidence',row['id']);return {k:row.get(k) for k in ['id','ref','name','sha','purpose','contract_id']}
    @app.get('/api/migration/evidence/{id}/file')
    def evidence_file(r:Request,id:str):
        who(r)
        with tx() as c:
            e=a.must(c,'migration_evidence',id);b=get_blob(c,e['blob_id'])
            if not b:raise HTTPException(404,'File not found.')
            return Response(b.data,media_type=b.mime,headers={'Content-Disposition':'attachment; filename="'+re.sub(r'[^A-Za-z0-9_.-]','_',b.name)+'"'})
    @app.post('/api/migration/inspect')
    async def inspect_source(r:Request,file:UploadFile=File(...)):
        who(r);form=await r.form();name=clean(Path(file.filename or '').name,180);raw=await file.read(MAX_FILE+1);return legacy_rows(name,raw,form.get('sheet',''),form.get('header_row','1'),True)
    @app.post('/api/migration/stage')
    async def stage(r:Request,file:UploadFile=File(...)):
        actor=who(r);form=await r.form();name=clean(Path(file.filename or '').name,180);source_name=clean(form.get('source') or name,240);raw=await file.read(MAX_FILE+1);data=mapped_file(name,raw,form) if form.get('mapping') else parse_file(name,raw,form.get('dataset',''));sha=fingerprint(data)
        with tx() as c:
            existing=by_ref(c,'migration_batch',sha)
            if existing and existing['status']=='committed':return {k:existing[k] for k in ['id','ref','status','review']}
            result=run(a,c,data,actor,True)
            if existing:existing.update(review=result,status='ready' if result['ready'] else 'exceptions');save(c,'migration_batch',existing);row=existing
            else:row=add(c,'migration_batch',dict(name=name,source=source_name,sha=sha,source_file_sha=hashlib.sha256(raw).hexdigest(),mapping=form.get('mapping'),source_sheet=form.get('sheet'),header_row=form.get('header_row'),rows=data,review=result,status='ready' if result['ready'] else 'exceptions',created_date=a.today().isoformat()),sha)
            audit(c,actor,'migration.stage',row['id']);return {k:row[k] for k in ['id','ref','status','review']}
    @app.post('/api/migration/{id}/revalidate')
    def revalidate(r:Request,id:str,d:dict):
        actor=who(r)
        with tx() as c:
            row=a.must(c,'migration_batch',id)
            if row['status']=='committed':return {k:row[k] for k in ['id','ref','status','review']}
            result=run(a,c,row['rows'],actor,True);row.update(review=result,status='ready' if result['ready'] else 'exceptions');save(c,'migration_batch',row);return {k:row[k] for k in ['id','ref','status','review']}
    @app.get('/api/migration/{id}/review')
    def review(r:Request,id:str):
        who(r)
        with tx() as c:
            row=a.must(c,'migration_batch',id);return {k:row[k] for k in ['id','ref','status','review','rows']}
    @app.post('/api/migration/{id}/commit')
    def commit(r:Request,id:str,d:dict):
        s=a.get_actor(r);actor=s['email'];projects.check(d);note=clean(d.get('note',''),800)
        with tx() as c:
            if a.identity.approval_required(c) and s['role']!='owner':raise HTTPException(403,'Owner review required for historical migration under journal approval policy.')
            row=a.must(c,'migration_batch',id)
            if row['status']=='committed':return {k:row[k] for k in ['id','ref','status','review']}
            if row['status']!='ready' or d.get('sha')!=row['sha']:raise Invalid('Review the current successful preview and fingerprint before commit.')
            result=run(a,c,row['rows'],actor,False)
            if not result['ready']:raise Invalid('Commit revalidation failed; no rows imported. Revalidate and resolve exceptions. '+result['errors'][0]['error'])
            row.update(status='committed',review=result,committed_at=datetime.now(timezone.utc).isoformat(),committed_by=actor,review_note=note);save(c,'migration_batch',row);audit(c,actor,'migration.commit',id);return {k:row[k] for k in ['id','ref','status','review']}
    @app.post('/api/migration/clients/{id}/release-hold')
    def release_hold(r:Request,id:str,d:dict):
        actor=who(r);projects.check(d);note=clean(d.get('note',''),800)
        with tx() as c:
            cl=a.must(c,'client',id)
            if not cl.get('migration_hold'):raise Invalid('No migration hold exists.')
            if cl['frequency']=='advanced':
                if d.get('advanced_reconciled') is not True:raise Invalid('Explicit advanced-billing history reconciliation required.')
                if any(t.get('client_id')==id and t['status']=='approved' and t['billable_minutes']>0 and not t.get('invoice_id') and not t.get('historical_import') and t['date']<a.today().isoformat() for t in all_of(c,'timesheet')) or any(m.get('client_id')==id and m['status']=='accepted' and not m.get('invoice_id') and m['date']<a.today().isoformat() for m in all_of(c,'milestone')):raise Invalid('Reconcile prior approved billable work or milestones before release.')
            if any(x['status']=='draft' and x['client_id']==id for x in all_of(c,'invoice')):raise Invalid('Resolve drafts before release.')
            if cl['frequency']=='recurring':
                missing=[m for m in cl['months'] if month_date(m,cl['billing_day'])<a.today() and not by_ref(c,'occurrence',cl['id']+':'+m)]
                if missing:raise Invalid('Historical recurring occurrences missing: '+', '.join(missing)+'. Import original invoices or review the contract schedule before release.')
            cl.update(migration_hold=False,auto_issue=False);save(c,'client',cl);audit(c,actor,'migration.release_hold',id);add(c,'migration_release',dict(client_id=id,note=note,actor=actor));return {'released':True}
