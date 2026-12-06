"""R15 bounded driver-based management forecast and immutable budget versions.
Amounts are paise. Scenario entries never reach the statutory journal.
"""
import hashlib,json,os
from datetime import date,datetime,timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select
from fastapi import Request,HTTPException
from engine import Invalid,money,rate,pct,iso,clean,month_date,bounds_int
from store import tx,all_of,by_ref,by_id,add,audit,records,TENANT
from chart import CHART
import books,controls,treasury

FIELDS=('revenue','payroll','operating_cost','capex','depreciation','loan_draw','loan_repay')

def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def ledger_sha(c,cutoff):return sha(sorted([j for j in all_of(c,'journal') if j['date']<=cutoff],key=lambda j:j['id']))
def moneystr(n):return f'{n//100}.{n%100:02d}'
def month_after(m,i):return treasury.month_key(treasury.month_index(m)+i)

def parse_plan(d):
    raw=d.get('months');reserve=money(d.get('reserve','0'))
    if not isinstance(raw,list) or not 1<=len(raw)<=12 or any(not isinstance(x,dict) for x in raw):raise Invalid('Provide 1–12 ordered monthly assumptions.')
    months=[]
    for x in raw:
        row={k:money(x.get(k,'0')) for k in FIELDS};row.update(collection_rate=rate(x.get('collection_rate')),supplier_payment_rate=rate(x.get('supplier_payment_rate')));months.append(row)
    return dict(months=months,reserve=reserve,downside_revenue=rate(d.get('downside_revenue','80')),downside_collection=rate(d.get('downside_collection','80')),upside_revenue=bounds_int(d.get('upside_revenue',110),100,200)*100,upside_collection=bounds_int(d.get('upside_collection',110),100,200)*100,downside_cost=bounds_int(d.get('downside_cost',110),100,200)*100)

def compute(opening,base_month,assumptions):
    """Simplified book bridge: all scenario sales invoiced/earned, all opex accrued AP,
    payroll paid immediately, cash capex and depreciation, explicit loan changes.
    Existing other GL balances held constant. No forecast taxes or statutory determinations.
    """
    def scaled(n,bps):return pct(n,bps)
    result={}
    for label,rm,cm,om in [('base',10000,10000,10000),('downside',assumptions['downside_revenue'],assumptions['downside_collection'],assumptions['downside_cost']),('upside',assumptions['upside_revenue'],assumptions['upside_collection'],10000)]:
        b=dict(opening);rows=[]
        for i,x in enumerate(assumptions['months'],1):
            rev=scaled(x['revenue'],rm);payroll=scaled(x['payroll'],om);opex=scaled(x['operating_cost'],om);capex=x['capex'];dep=x['depreciation'];draw=x['loan_draw'];repay=x['loan_repay']
            if min(b['1200'],-b['2100'],-b['2500'])<0:raise Invalid('Opening AR, AP or loan control has unsupported sign. Reconcile before modelling.')
            collected=scaled(b['1200']+rev,min(10000,scaled(x['collection_rate'],cm)));supplier_paid=scaled(-b['2100']+opex,x['supplier_payment_rate'])
            if dep>max(0,b['1500']+b['1590']+capex) or repay>-b['2500']+draw:raise Invalid('Scenario depreciation or loan repayment exceeds the supported carrying balance.')
            op=collected-supplier_paid-payroll;invest=-capex;finance=draw-repay;profit=rev-payroll-opex-dep;start_cash=sum(b[k] for k,v in CHART.items() if v[2]=='cash')
            b['1100']+=op+invest+finance;b['1200']+=rev-collected;b['2100']+=supplier_paid-opex;b['1500']+=capex;b['1590']-=dep;b['2500']+=repay-draw;b['3200']-=profit
            cash=sum(b[k] for k,v in CHART.items() if v[2]=='cash');assets=sum(b[k] for k,v in CHART.items() if v[1]=='asset');liab=-sum(b[k] for k,v in CHART.items() if v[1]=='liability');equity=-sum(b[k] for k,v in CHART.items() if v[1] in ('equity','income','expense'))
            if assets!=liab+equity or cash!=start_cash+op+invest+finance:raise Invalid('Scenario failed accounting bridge.')
            rows.append(dict(month=month_after(base_month,i),pnl={'revenue':rev,'payroll':payroll,'operating_cost':opex,'depreciation':dep,'profit':profit},balance_sheet={'assets':assets,'liabilities':liab,'equity':equity,'balanced':True,'receivables':b['1200'],'payables':-b['2100'],'loans':-b['2500']},cash_flow={'opening':start_cash,'operating':op,'investing':invest,'financing':finance,'closing':cash},reserve_gap=max(0,assumptions['reserve']-cash),funding_shortfall=max(0,-cash)))
        result[label]=rows
    return result

def snapshot(c,a,d,actor):
    month=d.get('base_month');end=month_date(month,31).isoformat()
    if end>=a.today().isoformat():raise Invalid('Use a completed historical month as the forecast base.')
    data=books.statements(c,month_date(month,1).isoformat(),end);opening={x['account']:x['closing'] for x in data['trial_balance']}
    if not data['balance_sheet']['balanced'] or opening['1120'] or opening['1130']:raise Invalid('Reconcile opening clearing accounts before creating an integrated scenario.')
    assumption=parse_plan(d);fingerprint=ledger_sha(c,end);scenarios=compute(opening,month,assumption)
    f=dict(base_month=month,as_of=end,source_sha=fingerprint,opening=opening,assumptions=assumption,scenarios=scenarios,reason=clean(d.get('reason',''),800),qualification='Management simulation only. Sales invoiced and recognised in the forecast month; payroll paid in month; opex via AP; no incremental GST/TDS/income tax, leases, deferred revenue or working-capital classes beyond AR/AP; other balances held constant. Negative cash is an unfunded gap.')
    key=sha(f);row=by_ref(c,'integrated_forecast',key)
    if not row:row=add(c,'integrated_forecast',dict(**f,created_by=actor),key);audit(c,actor,'fpna.forecast',row['id'])
    return row

def forecast_accuracy(c,forecast,today):
    """Compare frozen forecasts with completed posted periods. Never score a
    backfilled/within-period estimate as a pre-period prediction. All actuals
    remain provisional accounting records; not an ML validation claim."""
    ts=c.execute(select(records.c.created).where(records.c.tenant==TENANT,records.c.kind=='integrated_forecast',records.c.id==forecast['id'])).scalar_one()
    created=datetime.fromtimestamp(ts/1000000,timezone.utc).astimezone(ZoneInfo(os.getenv('TZ_NAME','Asia/Kolkata'))).date()
    if forecast['source_sha']!=ledger_sha(c,forecast['as_of']):
        return dict(status='stale_base',created_on=created.isoformat(),rows=[],metrics={},notice='Base ledger changed after forecast creation; no comparable score.')
    b=books.statements(c,month_date(forecast['base_month'],1).isoformat(),forecast['as_of'])
    baseline=dict(revenue=b['pnl']['income'],profit=b['pnl']['profit'],cash=b['cash_flow']['closing'])
    cutoff=by_ref(c,'migration_cutoff','opening');locks=[x['ref'] for x in all_of(c,'period_lock')]
    rows=[];metrics={}
    for x in forecast['scenarios']['base']:
        first,last=month_date(x['month'],1),month_date(x['month'],31)
        if last>=today:continue
        if cutoff and first.isoformat()<=cutoff['date']:continue
        actual=books.statements(c,first.isoformat(),last.isoformat())
        if not actual['balance_sheet']['balanced']:raise Invalid('Actual statements do not balance.')
        observed=dict(revenue=actual['pnl']['income'],profit=actual['pnl']['profit'],cash=actual['cash_flow']['closing'])
        estimate=dict(revenue=x['pnl']['revenue'],profit=x['pnl']['profit'],cash=x['cash_flow']['closing'])
        eligible=created<first
        rows.append(dict(month=x['month'],classification='pre_period' if eligible else 'retrospective_or_in_period',actual=observed,forecast=estimate,baseline=baseline,absolute_error={k:abs(estimate[k]-observed[k]) for k in observed},baseline_absolute_error={k:abs(baseline[k]-observed[k]) for k in observed},ledger_sha=ledger_sha(c,last.isoformat()),frozen_period=any(v>=x['month'] for v in locks)))
    eligible=[r for r in rows if r['classification']=='pre_period']
    for k in baseline:
        metrics[k]=dict(count=len(eligible),absolute_error_sum=sum(r['absolute_error'][k] for r in eligible),baseline_error_sum=sum(r['baseline_absolute_error'][k] for r in eligible))
    return dict(status='recorded_comparison' if rows else 'awaiting_completed_period',created_on=created.isoformat(),rows=rows,metrics=metrics,notice='Provisional posted actuals. Only forecasts created before the target month enter error totals; no look-ahead scoring. Baseline holds the forecast base month constant. Open periods can change. Not a statistical or predictive-model qualification.')

def budgets(c,month):return [x for x in all_of(c,'budget_version') if x['month']==month]
def period_summary(c,data):
    month=data['month'];actual={'revenue':data['pnl']['income'],'expense':data['pnl']['expenses'],'profit':data['pnl']['profit']};versions=budgets(c,month);b=versions[-1] if versions else None
    if b:
        bv={'revenue':b['revenue'],'expense':b['expense'],'profit':b['revenue']-b['expense']};variance={k:actual[k]-bv[k] for k in actual}
    else:bv=None;variance=None
    candidates=[x for x in all_of(c,'integrated_forecast') if x['as_of']==data['as_of']];f=candidates[-1] if candidates else None
    if f:f={**f,'stale':f['source_sha']!=ledger_sha(c,f['as_of'])}
    contributions=[]
    for cl in data['clients']:
        alloc=data['workforce']['allocation'].get(cl['client_id']);priced=alloc is not None and alloc['unpriced_minutes']==0
        contributions.append(dict(client_id=cl['client_id'],name=cl['name'],revenue=cl['recognised'],allocated_time_cost=alloc['allocated_cost'] if alloc else None,contribution_after_priced_time=cl['recognised']-alloc['allocated_cost'] if priced else None,qualification='Approved time cost only; not fully allocated profit.'))
    return dict(actual=actual,budget=bv,budget_id=b['id'] if b else None,variance=variance,forecast=f,client_contribution=contributions)

def install(a):
    @a.app.get('/api/fpna')
    def state(r:Request,month:str):
        a.get_actor(r);month_date(month,1)
        with tx() as c:return period_summary(c,a.compute_cfo(month,connection=c))
    @a.app.get('/api/fpna/forecasts/{id}/accuracy')
    def accuracy(r:Request,id:str):
        a.get_actor(r)
        with tx() as c:
            forecast=a.must(c,'integrated_forecast',id)
            return forecast_accuracy(c,forecast,a.today())
    @a.app.post('/api/fpna/budgets')
    def budget(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d);month=d.get('month');month_date(month,1)
        with tx() as c:
            v=budgets(c,month);revenue=money(d.get('revenue'));expense=money(d.get('expense'));reason=clean(d.get('reason',''),800)
            row=add(c,'budget_version',dict(month=month,version=len(v)+1,revenue=revenue,expense=expense,reason=reason,created_by=s['email'],supersedes=v[-1]['id'] if v else None),month+':'+str(len(v)+1));audit(c,s['email'],'fpna.budget.version',row['id']);return row
    @a.app.post('/api/fpna/forecasts')
    def forecast(r:Request,d:dict):
        s=a.get_actor(r);controls.confirm(d)
        with tx() as c:return snapshot(c,a,d,s['email'])
