"""R04 controlled contract transitions, accountant grants, posting freezes and sandbox settlements."""
import os, re, secrets, hmac, time, json, hashlib, calendar, csv, io
from datetime import date, timedelta
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from engine import Invalid, clean, iso, money, rate, month_date, check_evidence, bounds_int, email
from store import tx, all_of, by_id, by_ref, add, save, audit, sec_get, sec_set, sec_del
import books
import adjustments

def confirm(d):
    if d.get('confirm') is not True: raise Invalid('Explicit source review and authorisation required.')

def transition_due(c,cl,dt):
    return any(x["client_id"]==cl["id"] and x["prior_contract_id"]==cl["contract_id"] and x["status"]=="proposed" and x["terms"]["start"]<=dt for x in all_of(c,"contract_transition"))

def transition_blockers(c,cl,start):
    blockers=[]; cid=cl['id']; version=cl['contract_id']
    inv=[i for i in all_of(c,'invoice') if i['client_id']==cid and i['contract_id']==version]
    if any(i['status']=='draft' for i in inv):blockers.append('Outstanding draft invoices must be resolved.')
    if cl['frequency']=='recurring':
        for m in cl['months']:
            if month_date(m,cl['billing_day']).isoformat()<start and not any(i['period']==m and i['status']=='issued' for i in inv):blockers.append('Unissued prior contracted occurrence: '+m)
    if cl['frequency'] in ('once','milestone') and cl['base'] and not any(i['status']=='issued' for i in inv):blockers.append('Original fixed-fee obligation remains unresolved.')
    plans=[p for p in all_of(c,'rate_plan') if p['client_id']==cid and p['contract_id']==version];ids={p['id'] for p in plans}
    for t in all_of(c,'timesheet'):
        if t.get('plan_id') in ids and (t['status']=='submitted' or (t['status']=='approved' and t['billable_minutes'] and not t['invoice_id'])):blockers.append('Unresolved time record: '+t['id'])
    for m in all_of(c,'milestone'):
        if m['plan_id'] in ids and m['status']=='accepted' and not m['invoice_id']:blockers.append('Unbilled accepted milestone: '+m['id'])
    for p in plans:
        if p['unit']=='milestone' and not any(m['plan_id']==p['id'] and m['invoice_id'] for m in all_of(c,'milestone')):blockers.append('Unresolved milestone obligation: '+p['label'])
    return blockers

def close_review(c,month,now):
    start=month_date(month,1).isoformat();end=month_date(month,31).isoformat()
    if end>=now:raise Invalid('Only completed accounting months may be frozen.')
    s=books.statements(c,start,end);tb={x['account']:x['closing'] for x in s['trial_balance']}; blockers=[]
    if s['debits']!=s['credits'] or not s['balance_sheet']['balanced']:blockers.append('Unbalanced books.')
    inv=[x for x in all_of(c,'invoice') if x['status']=='issued' and x['issue_date']<=end];payments=[p for p in all_of(c,'payment') if p['status']=='confirmed' and p['received_date']<=end];ar=sum(x['gross']-sum(p['amount']+p['tds'] for p in payments if p['invoice_id']==x['id'])-adjustments.applied(c,x['id'],end) for x in inv)
    bills=[x for x in all_of(c,'vendor_bill') if x['date']<=end];vp=[p for p in all_of(c,'vendor_payment') if p['date']<=end];ap=sum(x['amount']-x.get('withheld',0)-sum(p['amount'] for p in vp if p['bill_id']==x['id']) for x in bills)
    if ar!=tb['1200']:blockers.append('Receivable control differs from subledger.')
    if adjustments.refund_total(c,end)!=-tb['2220']:blockers.append('Customer refund liability differs from subledger.')
    if ap!=-tb['2100']:blockers.append('Payable control differs from subledger.')
    if any(tb[x] for x in ('1120','1130','2410')):blockers.append('Unresolved bank, gateway or payroll clearing balance.')
    matched={x['journal_id']:x['posting_id'] for x in all_of(c,'bank_match')};posted={j['id']:j for j in all_of(c,'journal')}
    if any(j['date']<=end and j['source']!='bank_match' and sum(l['debit']-l['credit'] for l in j['lines'] if l['account']=='1120') and (j['id'] not in matched or posted.get(matched[j['id']],{}).get('date','9999')>end) for j in posted.values()):blockers.append('Individual bank movements remain unmatched at the reporting cutoff, regardless of net balance.')
    settled={p['id']:by_ref(c,'settled_capture',p['id']) for p in payments if p['mode']=='razorpay'}
    if any(not x or (by_id(c,'gateway_settlement',x['settlement_id']) or {}).get('date','9999')>end for x in settled.values()):blockers.append('Individual gateway captures remain unsettled at the reporting cutoff.')
    for r in all_of(c,'customer_refund'):
        if r.get('mode')=='razorpay_test' and r['date']<=end:
            settlement=by_ref(c,'settled_refund',r['id'])
            if not settlement or (by_id(c,'gateway_settlement',settlement['settlement_id']) or {}).get('date','9999')>end:
                blockers.append('Individual gateway refunds remain unsettled at the reporting cutoff.');break
    if any(x['status']=='unmatched' and x['date']<=end for x in all_of(c,'bank_line')):blockers.append('Unmatched imported bank statement lines.')
    if any(x['status']=='draft' and x['issue_date']<=end for x in all_of(c,'invoice')):blockers.append('Unissued invoice drafts in or before period.')
    if any(p['status']=='reported' and p['received_date']<=end for p in all_of(c,'payment')):blockers.append('Unconfirmed payment evidence in or before period.')
    if any(p['status']=='pending' and p['date']<=end for p in all_of(c,'journal_proposal')):blockers.append('Independent journal review remains pending in or before period.')
    if any(p['status']=='pending' and p['date']<=end for kind in ('statutory_assessment','statutory_external_sale','statutory_purchase','statutory_itc','statutory_tds_deposit','statutory_itc_reversal') for p in all_of(c,kind)):blockers.append('Statutory accounting review remains pending in or before period.')
    import tax_settlement
    tax=tax_settlement.balance_summary(c,start,end,tb)
    if not tax['tds_control']['reconciled']:blockers.append('Reviewed supplier withholding control differs from subledger.')
    if not tax['itc_control']['reconciled']:blockers.append('Reviewed book input credit control differs from subledger.')
    import treasury
    blockers.extend(treasury.blockers(treasury.summary(c,start,end,tb)))
    import payroll_review
    blockers.extend(payroll_review.blockers(payroll_review.summary(c,start,end,tb)))
    return dict(month=month,through=end,ar=ar,ap=ap,blockers=blockers,report=s,qualification='Administrative posting freeze only; not statutory close or confirmation of opening balances, tax or payroll compliance.')

def install(a):
    app=a.app
    def admin(r):return a.get_actor(r)['email']
    def now():return a.today().isoformat()
    def must(c,k,id):return a.must(c,k,id)
    @app.get('/api/controls')
    def control_state(r:Request):
        admin(r)
        with tx() as c:
            return dict(transitions=all_of(c,'contract_transition'),history=all_of(c,'contract_history'),locks=[{k:v for k,v in x.items() if k!='snapshot'} for x in all_of(c,'period_lock')],accountants=all_of(c,'accountant'),settlements=all_of(c,'gateway_settlement'),captures=[dict(id=p['id'],reference=p['reference'],date=p['received_date'],amount=p['amount']) for p in all_of(c,'payment') if p['mode']=='razorpay' and p['status']=='confirmed' and not by_ref(c,'settled_capture',p['id'])],gateway_refunds=[dict(id=x['id'],ref=x['ref'],date=x['date'],amount=x['amount']) for x in all_of(c,'customer_refund') if x.get('mode')=='razorpay_test' and not by_ref(c,'settled_refund',x['id'])],renewals=[dict(id=x['id'],name=x['name'],end=x['end'],days=(date.fromisoformat(x['end'])-date.fromisoformat(now())).days) for x in all_of(c,'client') if x['status']=='active'])
    @app.post('/api/legal/transitions')
    def propose(r:Request,d:dict):
        actor=admin(r);confirm(d);start,end=iso(d.get('start')),iso(d.get('end'));kind=d.get('kind');freq=d.get('frequency');base=money(d.get('base'));day=bounds_int(d.get('billing_day'),1,31);due=bounds_int(d.get('due_days'),0,365)
        if kind not in ('renewal','amendment') or freq not in ('once','recurring','advanced') or end<start or start<now() or (base==0)!=(freq=='advanced'):raise Invalid('Use future-effective approved terms and supported fee model.')
        months=d.get('months',[])
        if not isinstance(months,list) or len(months)>120 or (freq=='recurring' and not months) or (freq!='recurring' and months):raise Invalid('Invalid billing occurrence list.')
        for m in months:
            if not start<=month_date(m,day).isoformat()<=end:raise Invalid('Occurrence outside new term.')
        with tx() as c:
            cl=must(c,'client',d.get('client_id'));contract=must(c,'contract',d.get('contract_id'))
            if cl['status']!='active' or contract['id']==cl['contract_id'] or contract['sha']==cl['contract_sha']:raise Invalid('New signed source version required.')
            if kind=='renewal' and start<=cl['end']:raise Invalid('Renewal must begin after original term.')
            if kind=='amendment' and not cl['start']<start<=cl['end']:raise Invalid('Amendment must take effect within current term.')
            if kind=='amendment' and (cl['frequency'] not in ('recurring','advanced') or freq!=cl['frequency']):raise Invalid('Only prospective same-model recurring or advanced amendments are qualified. Fixed-fee repricing and billing-model changes need controlled adjustment.')
            if any(x['client_id']==cl['id'] and x['status']=='proposed' for x in all_of(c,'contract_transition')):raise Invalid('Review existing pending transition first.')
            # Legacy once keys and same-month recurring keys cannot be reused silently.
            for m in months:
                if by_ref(c,'occurrence',cl['id']+':'+m):raise Invalid('Existing occurrence conflicts with new term: '+m)
            ev=check_evidence(contract['pages'],d.get('evidence'),['party','fee','duration','billing'])
            terms=dict(contract_id=contract['id'],contract_sha=contract['sha'],start=start,end=end,frequency=freq,base=base,months=sorted(set(months)),billing_day=day,due_days=due,gst_rate=rate(d.get('gst_rate')),tds_rate=rate(d.get('tds_rate')),tax_basis=clean(d.get('tax_basis',''),800),description=clean(d.get('description',''),600),evidence=ev)
            row=add(c,'contract_transition',dict(client_id=cl['id'],client_name=cl['name'],kind=kind,prior_contract_id=cl['contract_id'],prior_contract_sha=cl['contract_sha'],terms=terms,status='proposed',proposed_by=actor,reason=clean(d.get('reason',''),600)));audit(c,actor,'legal.transition.propose',row['id']);return row
    @app.post('/api/legal/transitions/{id}/activate')
    def activate(r:Request,id:str,d:dict):
        actor=admin(r);confirm(d)
        with tx() as c:
            t=must(c,'contract_transition',id);cl=must(c,'client',t['client_id']);terms=t['terms']
            if t['status']!='proposed' or cl['contract_id']!=t['prior_contract_id'] or now()!=terms['start']:raise Invalid('Transition is stale, already resolved or outside effective window.')
            blockers=transition_blockers(c,cl,terms['start'])
            if blockers:raise Invalid('Transition blocked: '+'; '.join(blockers[:8]))
            for m in terms['months']:
                if by_ref(c,'occurrence',cl['id']+':'+m):raise Invalid('Billing occurrence conflict: '+m)
            old={k:cl[k] for k in terms};add(c,'contract_history',dict(client_id=cl['id'],terms=old,superseded_on=terms['start'],transition_id=id),id)
            # Preserve historical plans/time; block future submissions to superseded assignments.
            for p in all_of(c,'rate_plan'):
                if p['client_id']==cl['id'] and p['contract_id']==cl['contract_id']:
                    p['status']='superseded';save(c,'rate_plan',p)
                    for assignment in all_of(c,'assignment'):
                        if assignment['plan_id']==p['id']:assignment['status']='superseded';save(c,'assignment',assignment)
            cl.update(terms,auto_issue=False,portal_share_contract=False,approved_by=actor,contract_versioned=True);save(c,'client',cl)
            t.update(status='activated',activated_by=actor,activated_on=now());save(c,'contract_transition',t);audit(c,actor,'legal.transition.activate',id);return t
    @app.post('/api/legal/transitions/{id}/cancel')
    def cancel(r:Request,id:str,d:dict):
        actor=admin(r);confirm(d);reason=clean(d.get('reason',''),600)
        with tx() as c:
            t=must(c,'contract_transition',id)
            if t['status']!='proposed':raise Invalid('Only pending proposals may be cancelled.')
            t.update(status='cancelled',cancel_reason=reason);save(c,'contract_transition',t);audit(c,actor,'legal.transition.cancel',id);return t
    @app.get('/api/controls/close')
    def review(r:Request,month:str):
        admin(r)
        with tx() as c:return close_review(c,month,now())
    @app.post('/api/controls/close')
    def freeze(r:Request,d:dict):
        actor=admin(r);confirm(d);note=clean(d.get('note',''),600);month=d.get('month')
        with tx() as c:
            s=close_review(c,month,now())
            if s['blockers']:raise Invalid('Posting freeze blocked: '+'; '.join(s['blockers']))
            if any(x['ref']>=month for x in all_of(c,'period_lock')):raise Invalid('Posting history is already frozen through this date.')
            sha=hashlib.sha256(json.dumps(s,sort_keys=True).encode()).hexdigest();row=add(c,'period_lock',dict(through=s['through'],note=note,snapshot=s,sha=sha,actor=actor,qualification=s['qualification']),month);audit(c,actor,'books.freeze',row['id']);return {k:v for k,v in row.items() if k!='snapshot'}
    @app.get('/api/controls/close/{id}')
    def frozen(r:Request,id:str):
        admin(r)
        with tx() as c:return must(c,'period_lock',id)
    @app.post('/api/controls/accountants')
    def grant(r:Request,d:dict):
        actor=admin(r);confirm(d);addr=email(d.get('email',''));start,end,expires=iso(d.get('start')),iso(d.get('end')),iso(d.get('expires'))
        if start>end or end>now() or expires<now() or (date.fromisoformat(expires)-date.fromisoformat(now())).days>365:raise Invalid('Use bounded historical reporting dates and access expiry within one year.')
        with tx() as c:
            if addr==a.ADMIN or any(x['email']==addr and x['status']=='active' for x in all_of(c,'accountant')):raise Invalid('Active grant already exists or account belongs to administrator.')
            row=add(c,'accountant',dict(name=clean(d.get('name',''),160),email=addr,start=start,end=end,expires=expires,status='active',version=secrets.token_hex(16),purpose=clean(d.get('purpose',''),600)));audit(c,actor,'accountant.grant',row['id']);a.queue(c,'accountant:'+row['id'],addr,'Hue Cycle Labs | Accountant workspace','You have read-only access for an approved reporting window. Sign in at '+os.getenv('PUBLIC_ORIGIN','')+'/accounts.');return row
    @app.post('/api/controls/accountants/{id}/revoke')
    def revoke(r:Request,id:str,d:dict):
        actor=admin(r);confirm(d)
        with tx() as c:
            x=must(c,'accountant',id);x['status']='revoked';x['version']=secrets.token_hex(16);save(c,'accountant',x);audit(c,actor,'accountant.revoke',id);return {'status':'revoked'}
    def accountant(r):
        token=r.cookies.get('hcf_accounts','')
        if not token or len(token)>100:raise HTTPException(401,'Accountant sign in required.')
        with tx() as c:
            s=sec_get(c,'accounts:'+a.digest(token));x=by_id(c,'accountant',s['id']) if s else None
            if not x or x['status']!='active' or x['expires']<now() or x['version']!=s['version']:raise HTTPException(401,'Accountant sign in required.')
        if r.method!='GET' and not hmac.compare_digest(s['csrf'],r.headers.get('x-csrf-token','')):raise HTTPException(403,'Invalid request token.')
        return s,x
    @app.get('/accounts')
    def account_home():return HTMLResponse((a.ROOT/'static/accounts.html').read_text())
    @app.post('/api/accounts/start')
    def start_auth(r:Request,d:dict):
        a.origin_guard(r);addr=email(d.get('email',''));challenge=secrets.token_urlsafe(32);code=f'{secrets.randbelow(1000000):06d}'
        if not a.mail.configured():raise HTTPException(503,'Verification email unavailable.')
        with tx() as c:
            a.rate_limit(c,'accounts-ip:'+a.digest(r.client.host if r.client else 'unknown'),20,900);a.rate_limit(c,'accounts-email:'+a.digest(addr),5,900)
            x=next((x for x in all_of(c,'accountant') if x['email']==addr and x['status']=='active' and x['expires']>=now()),None)
            if x:sec_set(c,'accounts-otp:'+a.digest(challenge),dict(id=x['id'],version=x['version'],code=a.digest(challenge+':'+code),attempts=0,expiry=int(time.time()+300)),300)
        if x:
            try:a.mail.send(addr,'Hue Cycle Labs | Accountant verification','Your one-time code is '+code+'. It expires in five minutes.')
            except Exception:
                with tx() as c:sec_del(c,'accounts-otp:'+a.digest(challenge))
        res=JSONResponse({'status':'otp_requested'});res.set_cookie('hcf_accounts_challenge',challenge,httponly=True,secure=a.SECURE,samesite='strict',max_age=300,path='/');return res
    @app.post('/api/accounts/verify')
    def verify_auth(r:Request,d:dict):
        a.origin_guard(r);ch=r.cookies.get('hcf_accounts_challenge','');code=str(d.get('code',''));token=None
        if not ch or len(ch)>100 or not re.fullmatch(r'\d{6}',code):raise HTTPException(401,'Invalid code.')
        key='accounts-otp:'+a.digest(ch)
        with tx() as c:
            s=sec_get(c,key);x=by_id(c,'accountant',s['id']) if s else None
            if x and x['status']=='active' and x['expires']>=now() and x['version']==s['version'] and s['attempts']<5:
                if hmac.compare_digest(s['code'],a.digest(ch+':'+code)):
                    token=secrets.token_urlsafe(32);sec_del(c,key);sec_set(c,'accounts:'+a.digest(token),dict(id=x['id'],version=x['version'],csrf=secrets.token_urlsafe(32)),8*3600);audit(c,x['email'],'accountant.login',x['id'])
                else:s['attempts']+=1;sec_set(c,key,s,max(1,s['expiry']-int(time.time())))
        if not token:raise HTTPException(401,'Invalid or expired code.')
        res=JSONResponse({'status':'signed_in'});res.delete_cookie('hcf_accounts_challenge',path='/');res.set_cookie('hcf_accounts',token,httponly=True,secure=a.SECURE,samesite='strict',max_age=8*3600,path='/');return res
    @app.post('/api/accounts/logout')
    def logout(r:Request):
        s,x=accountant(r)
        with tx() as c:sec_del(c,'accounts:'+a.digest(r.cookies['hcf_accounts']));audit(c,x['email'],'accountant.logout',x['id'])
        res=JSONResponse({'ok':True});res.delete_cookie('hcf_accounts',path='/');return res
    @app.get('/api/accounts/state')
    def account_state(r:Request,start:str=None,end:str=None):
        s,x=accountant(r);start=iso(start or x['start']);end=iso(end or x['end'])
        if not x['start']<=start<=end<=x['end']:raise HTTPException(403,'Reporting period outside grant.')
        with tx() as c:
            # Explicit projection: aggregated books and journal lines only; no private documents, staff identity or internal notes.
            b=books.statements(c,start,end);j=[dict(date=q['date'],source=q['source'],lines=[{k:l[k] for k in ('account','debit','credit')} for l in q['lines']]) for q in b['journals']]
            return dict(csrf=s['csrf'],grant={k:x[k] for k in ('name','start','end','expires')},start=start,end=end,trial_balance=b['trial_balance'],pnl=b['pnl'],balance_sheet=b['balance_sheet'],cash_flow=b['cash_flow'],journals=j,exceptions=['Opening balances and statutory policies require qualification.','Unmapped cash movements require verification.' if b['cash_flow']['unmapped'] else 'No net unmapped movement in this report; source completeness not certified.'],status='provisional')
    @app.get('/api/accounts/trial-balance.csv')
    def accountant_export(r:Request,start:str=None,end:str=None):
        b=account_state(r,start,end);out=io.StringIO();w=csv.writer(out);w.writerow(['Account','Name','Opening INR','Debit INR','Credit INR','Closing INR']);fmt=lambda n:f'{n//100}.{n%100:02d}' if n>=0 else '-'+f'{(-n)//100}.{(-n)%100:02d}'
        for x in b['trial_balance']:w.writerow([x['account'],x['name']]+[fmt(x[k]) for k in ('opening','debits','credits','closing')])
        return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="trial-balance-provisional.csv"'})
    @app.post('/api/controls/settlements')
    def settle(r:Request,d:dict):
        actor=admin(r);confirm(d)
        if not a.razor_ready():raise Invalid('Only configured Razorpay test settlement workflow is enabled.')
        ref=clean(d.get('reference',''),120);fee=money(d.get('fee'));tax=money(d.get('fee_tax'));ids=d.get('payment_ids',[]);refund_ids=d.get('refund_ids',[]);note=clean(d.get('evidence',''),800)
        if not isinstance(ids,list) or not isinstance(refund_ids,list) or not 1<=len(ids)+len(refund_ids)<=100 or any(not isinstance(x,str) for x in ids+refund_ids) or len(set(ids))!=len(ids) or len(set(refund_ids))!=len(refund_ids):raise Invalid('Select distinct verified captures and/or processed refunds.')
        with tx() as c:
            if by_ref(c,'gateway_settlement',ref.casefold()):raise Invalid('Settlement already recorded.')
            line=must(c,'bank_line',d.get('line_id'));dt=line['date'];ps=[must(c,'payment',i) for i in ids];rs=[must(c,'customer_refund',i) for i in refund_ids]
            if line['status']!='unmatched' or by_ref(c,'bank_reference',line['reference'].casefold()) or any(p['mode']!='razorpay' or p['status']!='confirmed' or p['received_date']>dt or by_ref(c,'settled_capture',p['id']) or not by_ref(c,'journal','receipt:'+p['id']) for p in ps) or any(r.get('mode')!='razorpay_test' or r['date']>dt or by_ref(c,'settled_refund',r['id']) or not by_ref(c,'journal','gateway_refund:'+r['id']) for r in rs):raise Invalid('Bank line, capture or refund is not eligible.')
            gross=sum(p['amount'] for p in ps);refunds=sum(r['amount'] for r in rs);clearing=gross-refunds;net=clearing-fee-tax
            if not net or line['net']!=net:raise Invalid('Settlement does not reconcile: captures less refunds, fees and fee tax must equal statement movement. Zero-net settlement needs separate evidence workflow.')
            # Fee tax expensed, not unqualified ITC. Negative net is a bank debit.
            j=books.post(c,'gateway_settlement','gateway_settlement:'+ref.casefold(),dt,[books.line('1100',max(net,0),max(-net,0)),books.line('5300',fee+tax),books.line('1130',max(-clearing,0),max(clearing,0))],actor,'TEST settlement / '+ref)
            row=add(c,'gateway_settlement',dict(reference=ref,date=dt,gross=gross,refunds=refunds,fee=fee,fee_tax=tax,net=net,payment_ids=ids,refund_ids=refund_ids,line_id=line['id'],posting_id=j['id'],evidence=note,mode='test_reviewed_statement'),ref.casefold());add(c,'bank_reference',dict(posting_id=j['id']),line['reference'].casefold());line.update(status='matched',posting_id=j['id']);save(c,'bank_line',line)
            for p in ps:add(c,'settled_capture',dict(settlement_id=row['id']),p['id'])
            for r in rs:add(c,'settled_refund',dict(settlement_id=row['id']),r['id'])
            audit(c,actor,'gateway.settlement',row['id']);return row
