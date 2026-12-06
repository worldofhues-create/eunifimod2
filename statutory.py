"""R11: reviewed domestic service tax assessments and purchase accounting.
No embedded rate table, no statutory invoice issuance, no returns/ITC claims.
R12 adds reviewed supplier withholding, book ITC reversals and reconciled deposits.
Rules and evidence are entity-scoped. All amounts are integer paise.
"""
import hashlib, io, json, re
from fastapi import Request, UploadFile, File, HTTPException
from pypdf import PdfReader
from engine import Invalid, clean, iso, money, rate, pct
from store import tx, all_of, by_id, by_ref, add, save, blob, get_blob, audit
import books

TRANSITION='2026-04-01'
KINDS={'gst','tds'}

def act(dt):return 'Income-tax Act, 2025' if dt>=TRANSITION else 'Income-tax Act, 1961'
def withholding_trigger(credit_date,payment_date):
    dates=[iso(x) for x in (credit_date,payment_date) if x]
    if not dates:raise Invalid('Provide a reviewed expected credit or payment date.')
    return min(dates)
def confirm(d):
    if d.get('confirm') is not True:raise Invalid('Explicit review confirmation required.')
def actual(v,now):
    v=iso(v)
    if v>now:raise Invalid('Future evidence or posting date is not permitted.')
    return v

def state(v):
    v=clean(v,2)
    if not re.fullmatch(r'0[1-9]|1[0-9]|2[0-4]|2[6-9]|3[0-8]',v) or v=='28':raise Invalid('Use a supported domestic two-digit state code.')
    return v

def gstin(v):
    v=clean(v,15).upper()
    if not re.fullmatch(r'[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]',v):raise Invalid('GSTIN format is invalid; registration still requires independent verification.')
    state(v[:2]);return v

def fingerprint(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def evidence(c,id,kind):
    e=by_id(c,'statutory_document',id)
    if not e or e['kind']!=kind:raise Invalid('Upload an appropriate source document first.')
    b=get_blob(c,e['blob_id'])
    if not b or hashlib.sha256(b['data']).hexdigest()!=e['sha']:raise Invalid('Source document integrity failure.')
    return e

def new_rule(c,d,actor):
    confirm(d);kind=d.get('kind');code=clean(d.get('code',''),80).upper();start=iso(d.get('start'));end=iso(d.get('end'));r=rate(d.get('rate'));authority=clean(d.get('authority',''),500)
    if kind not in KINDS or end<start:raise Invalid('Invalid rule kind or effective interval.')
    if kind=='gst':
        if not re.fullmatch(r'\d{6}',code) or not r or r%2:raise Invalid('Use a six-digit SAC and a positive rate evenly divisible into two basis-point components.')
        tax_act='GST';basis='taxable_value'
    else:
        if act(start)!=act(end):raise Invalid('Split TDS rule at the 1 April 2026 Act transition.')
        tax_act=act(start);basis=d.get('basis')
        if basis not in ('taxable_value','gross_value'):raise Invalid('Select a reviewed withholding base.')
    e=evidence(c,d.get('document_id'),'rule')
    row=add(c,'statutory_rule',dict(kind=kind,code=code,start=start,end=end,rate=r,act=tax_act,basis=basis,authority=authority,document_id=e['id'],document_sha=e['sha'],status='pending',prepared_by=actor,reason=clean(d.get('reason',''),800)))
    audit(c,actor,'statutory.rule.prepare',row['id']);return row

def decide(c,row,d,actor,kind):
    confirm(d)
    if row['status']!='pending':raise Invalid('Only pending records can be decided.')
    if row['prepared_by']==actor:raise HTTPException(403,'Independent reviewer required.')
    choice=d.get('decision')
    if choice not in ('approve','reject'):raise Invalid('Choose approve or reject.')
    note=clean(d.get('note',''),800)
    row.update(status='approved' if choice=='approve' else 'rejected',reviewed_by=actor,review_note=note)
    save(c,kind,row);audit(c,actor,kind+'.'+choice,row['id']);return row

def rule(c,id,kind,dt):
    r=by_id(c,'statutory_rule',id)
    if not r or r['kind']!=kind or r['status']!='approved' or not r['start']<=dt<=r['end']:raise Invalid('Select an independently approved rule effective on the relevant date.')
    evidence(c,r['document_id'],'rule');return r

def gst_amount(base,r,supplier,pos):
    # Domestic non-SEZ forward-charge services only. Independent component rounding.
    if supplier==pos:
        if pos in ('04','26','31','35','38'):raise Invalid('Intra-territory UTGST is not supported in this candidate.')
        half=pct(base,r//2);return {'cgst':half,'sgst':half,'igst':0,'total':2*half}
    n=pct(base,r);return {'cgst':0,'sgst':0,'igst':n,'total':n}

def assessment(c,inv,d,issuer):
    if inv['status']!='draft' or inv['gst']<=0:raise Invalid('Use a GST-bearing draft invoice.')
    if d.get('scope')!='domestic_forward_charge_non_sez':raise Invalid('This path covers ordinary domestic forward-charge services only; no SEZ, export, RCM or exempt supply.')
    client=by_id(c,'client',inv['client_id'])
    if not client or client['contract_id']!=inv['contract_id'] or client['status']!='active':raise Invalid('Current active contract is required.')
    supplier=gstin(issuer);recipient=gstin(client.get('gstin',''));pos=state(d.get('place_of_supply'));dt=inv['issue_date'];gr=rule(c,d.get('gst_rule_id'),'gst',dt)
    if gr['code']!=client.get('sac'):raise Invalid('Rule SAC must match the reviewed client service classification.')
    # This narrow path only supports recipient-state ordinary B2B services; other POS needs specialist review.
    if pos!=recipient[:2] or client.get('place_of_supply')!=pos:raise Invalid('Recipient state, reviewed contract place of supply and selected state must agree.')
    comp=gst_amount(inv['base'],gr['rate'],supplier[:2],pos)
    if comp['total']!=inv['gst']:raise Invalid('Component total differs from draft GST; revise underlying commercial draft before review.')
    # The date is explicitly supplied by the reviewer; neither invoice date nor payment expectation establishes TDS liability.
    credit=iso(d.get('tds_credit_date')) if d.get('tds_credit_date') else None;payment=iso(d.get('tds_payment_date')) if d.get('tds_payment_date') else None;trigger=withholding_trigger(credit,payment);tr=rule(c,d.get('tds_rule_id'),'tds',trigger)
    withholding=pct(inv['base'] if tr['basis']=='taxable_value' else inv['gross'],tr['rate'])
    if withholding!=inv['expected_tds']:raise Invalid('Withholding expectation differs from draft; review contract and basis.')
    if inv['gross']!=inv['base']+comp['total'] or inv['expected_net']!=inv['gross']-withholding:raise Invalid('Invoice amounts are inconsistent.')
    return dict(invoice_id=inv['id'],invoice_ref=inv['ref'],client_id=inv['client_id'],date=dt,contract_id=inv['contract_id'],supplier_gstin=supplier,recipient_gstin=recipient,place_of_supply=pos,sac=gr['code'],base=inv['base'],gst=comp,expected_tds=withholding,expected_net=inv['expected_net'],gross=inv['gross'],gst_rule_id=gr['id'],tds_rule_id=tr['id'],tds_act=tr['act'],tds_event_date=trigger,tds_credit_date=credit,tds_payment_date=payment,tds_authority=tr['authority'],tds_basis=tr['basis'],gst_rule_rate=gr['rate'],tds_rule_rate=tr['rate'])

def purchase(c,d,issuer,now):
    confirm(d)
    if d.get('scope')!='domestic_forward_charge_non_sez' or d.get('withholding') not in ('reviewed_no_tds','reviewed_tds_at_credit'):raise Invalid('Only ordinary domestic forward-charge purchases with independently reviewed withholding treatment are supported.')
    v=by_id(c,'vendor',d.get('vendor_id'))
    if not v or v['status']!='active':raise Invalid('Active vendor required.')
    dt=actual(d.get('date'),now);due=iso(d.get('due_date'));ref=clean(d.get('reference',''),100);supplier=gstin(d.get('supplier_gstin'));recipient=gstin(issuer);pos=state(d.get('place_of_supply'));base=money(d.get('base'));gr=rule(c,d.get('gst_rule_id'),'gst',dt)
    if not base or due<dt or supplier==recipient or pos!=recipient[:2]:raise Invalid('Positive base, distinct registrations and reviewed recipient-state place of supply required.')
    comp=gst_amount(base,gr['rate'],supplier[:2],pos)
    if money(d.get('cgst','0'))!=comp['cgst'] or money(d.get('sgst','0'))!=comp['sgst'] or money(d.get('igst','0'))!=comp['igst']:raise Invalid('Supplier document component amounts do not match the reviewed rule.')
    e=evidence(c,d.get('document_id'),'supplier_invoice');key=v['id']+':'+ref.casefold()
    if by_ref(c,'vendor_bill',key) or any(x['vendor_key']==key and x['status']!='rejected' for x in all_of(c,'statutory_purchase')):raise Invalid('Supplier invoice already recorded or awaiting review.')
    if any(x.get('supplier_gstin')==supplier and x['reference'].casefold()==ref.casefold() and x['status']!='rejected' for x in all_of(c,'statutory_purchase')):raise Invalid('Duplicate supplier GSTIN and invoice reference.')
    if any(x['document_sha']==e['sha'] and x['status']!='rejected' for x in all_of(c,'statutory_purchase')):raise Invalid('Supplier document already used.')
    withholding=supplier_withholding(c,d,dt,base,base+comp['total'],supplier)
    return dict(**withholding,vendor_id=v['id'],vendor_name=v['name'],vendor_key=key,date=dt,due_date=due,reference=ref,supplier_gstin=supplier,recipient_gstin=recipient,place_of_supply=pos,base=base,gst=comp,gross=base+comp['total'],gst_rule_id=gr['id'],sac=gr['code'],document_id=e['id'],document_sha=e['sha'],withholding_basis=clean(d.get('withholding_basis',''),800),description=clean(d.get('description',''),500),status='pending')

def supplier_withholding(c,d,dt,base,gross,supplier):
    if d.get('withholding')=='reviewed_no_tds':
        if any(d.get(k) for k in ('tds_rule_id','tds_document_id','tds_deposit_due','tds_amount')):raise Invalid('No-TDS purchase cannot contain withholding instructions.')
        return dict(withholding='reviewed_no_tds',withheld=0)
    if d.get('withholding')!='reviewed_tds_at_credit' or d.get('no_earlier_credit_or_payment') is not True or d.get('applicability_reviewed') is not True:raise Invalid('Confirm actual deduction at first credit and reviewed applicability, thresholds and payee status. Advances and later corrections are not supported.')
    tr=rule(c,d.get('tds_rule_id'),'tds',dt);e=evidence(c,d.get('tds_document_id'),'withholding');due=iso(d.get('tds_deposit_due'));amt=pct(base if tr['basis']=='taxable_value' else gross,tr['rate'])
    if due<dt or not 0<amt<gross or money(d.get('tds_amount'))!=amt:raise Invalid('Reviewed deposit due date and exact positive withholding are required.')
    if clean(d.get('supplier_pan',''),10).upper()!=supplier[2:12]:raise Invalid('Reviewed PAN must match supplier GSTIN.')
    return dict(withholding='reviewed_tds_at_credit',withheld=amt,tds_rule_id=tr['id'],tds_document_id=e['id'],tds_document_sha=e['sha'],tds_deposit_due=due,tds_act=tr['act'],tds_code=tr['code'],tds_rate=tr['rate'],tds_basis=tr['basis'],supplier_pan=supplier[2:12],no_earlier_credit_or_payment=True,applicability_reviewed=True)


def external_sale(c,d,issuer,now,exclude=None,stored=False):
    """Record an already issued third-party tax document, never issue or file one."""
    import controls
    row=by_id(c,'statutory_assessment',d.get('assessment_id'))
    if not row or row['status']!='approved':raise Invalid('An independently approved invoice assessment is required.')
    inv=by_id(c,'invoice',row['invoice_id']);client=by_id(c,'client',row['client_id'])
    if not inv or not client or client.get('migration_hold') or not client['start']<=inv['issue_date']<=client['end'] or inv['issue_date']>now or controls.transition_due(c,client,inv['issue_date']):raise Invalid('Draft, contract, date or migration status requires review.')
    if any(x['ref']>=inv['issue_date'][:7] for x in all_of(c,'period_lock')):raise Invalid('Accounting history is frozen.')
    values=assessment(c,inv,{**row,'scope':'domestic_forward_charge_non_sez'},issuer)
    if fingerprint(values)!=row['sha']:raise Invalid('Invoice or source assessment changed; assess again.')
    e=evidence(c,d.get('document_id'),'customer_invoice');ref=clean(d.get('invoice_ref',''),100)
    if ref!=inv['ref'] or d.get('source_reviewed') is not True:raise Invalid('Original invoice must use this draft reference; confirm review of the already issued document.')
    actuals=d.get('amounts') if stored else {k:money(d.get(k,'0')) for k in ('base','cgst','sgst','igst','gross')}
    expected={'base':row['base'],'gross':row['gross'],**{k:row['gst'][k] for k in ('cgst','sgst','igst')}}
    if actuals!=expected:raise Invalid('Original document amounts must match every approved component.')
    if any(x['id']!=exclude and x['status']!='rejected' and (x['invoice_id']==inv['id'] or x['document_sha']==e['sha']) for x in all_of(c,'statutory_external_sale')):raise Invalid('Document or invoice already recorded or awaiting review.')
    b=get_blob(c,e['blob_id'])
    # Text check detects an obvious wrong attachment. It is not a substitute for authenticity or reviewer verification.
    try:
        reader=PdfReader(io.BytesIO(b['data']),strict=True);text=' '.join((p.extract_text() or '') for p in reader.pages)
    except Exception:raise Invalid('Original invoice must be a readable text PDF.')
    compact=re.sub(r'\s+','',text).upper()
    if any(v.upper() not in compact for v in (ref,row['supplier_gstin'],row['recipient_gstin'])):raise Invalid('PDF must contain the exact original invoice reference and both GSTINs.')
    for x in all_of(c,'invoice'):
        if x['status']!='issued' or not x.get('pdf_id') or not x.get('gst'):continue
        if x['pdf_id']==e['blob_id'] or x.get('external_source_sha')==e['sha']:raise Invalid('Original invoice PDF already used.')
        other=get_blob(c,x['pdf_id'])
        if other and hashlib.sha256(other['data']).hexdigest()==e['sha']:raise Invalid('Original invoice PDF already used.')
    return dict(assessment_id=row['id'],assessment_sha=row['sha'],invoice_id=inv['id'],invoice_ref=ref,date=inv['issue_date'],document_id=e['id'],document_sha=e['sha'],amounts=actuals,source_reviewed=True,external_issuance_evidence=clean(d.get('external_issuance_evidence',''),800),reason=clean(d.get('reason',''),800))

def summary(c,start,end):
    purchases=[x for x in all_of(c,'statutory_purchase') if x['status']=='approved' and start<=x['date']<=end]
    itc=[x for x in all_of(c,'statutory_itc') if x['status']=='approved' and start<=x['date']<=end]
    def totals(rows,field):return {k:sum(x[field][k] for x in rows) for k in ('cgst','sgst','igst','total')}
    sales=[x for x in all_of(c,'statutory_external_sale') if x['status']=='approved' and start<=x['date']<=end]
    sales_totals={k:sum(x['amounts'][k] for x in sales) for k in ('cgst','sgst','igst')};sales_totals['total']=sum(sales_totals.values())
    return dict(externally_recorded_sales_gst=sales_totals,externally_recorded_sales_count=len(sales),purchase_count=len(purchases),purchase_gross=sum(x['gross'] for x in purchases),purchase_tax=totals(purchases,'gst'),book_itc_reclassified=totals(itc,'components'),qualification='Book-only reviewed supplier GST and ITC reclassification; not GSTR-3B or statutory credit utilisation.')

def install(a):
    app=a.app
    def actor(r):
        s=a.get_actor(r)
        if s['role'] not in ('owner','administrator'):raise HTTPException(403,'Named administrator required.')
        return s['email']
    def now():return a.today().isoformat()
    def issuer():
        import os
        return os.getenv('ISSUER_GSTIN','')
    @app.get('/api/statutory')
    def overview(r:Request):
        actor(r)
        with tx() as c:return dict(issuer_gstin=issuer(),documents=all_of(c,'statutory_document'),rules=all_of(c,'statutory_rule'),assessments=all_of(c,'statutory_assessment'),external_sales=all_of(c,'statutory_external_sale'),purchases=all_of(c,'statutory_purchase'),itc_reviews=all_of(c,'statutory_itc'),itc_reversals=all_of(c,'statutory_itc_reversal'),tds_deposits=all_of(c,'statutory_tds_deposit'),qualification='Reviewed domestic service accounting candidate; no statutory invoice issuance, filing or ITC claim.')
    @app.post('/api/statutory/documents')
    async def upload(r:Request,file:UploadFile=File(...)):
        who=actor(r);f=await r.form();kind=f.get('kind');ref=clean(f.get('reference',''),180);data=await file.read(a.MAX_UPLOAD+1)
        if kind not in ('rule','supplier_invoice','customer_invoice','gstr2b','withholding','tds_challan','itc_reversal','asset_purchase','asset_disposal','payroll_review','payroll_deposit') or len(data)>a.MAX_UPLOAD or not data.startswith(b'%PDF'):raise Invalid('Upload a relevant PDF under 10 MB.')
        try:
            p=PdfReader(io.BytesIO(data),strict=True)
            if p.is_encrypted or not 1<=len(p.pages)<=150:raise ValueError()
        except Exception:raise Invalid('Provide a readable unencrypted PDF.')
        sha=hashlib.sha256(data).hexdigest()
        with tx() as c:
            if by_ref(c,'statutory_document',kind+':'+sha):raise Invalid('Document already uploaded for this category.')
            bid=blob(c,'statutory-evidence.pdf','application/pdf',data);e=add(c,'statutory_document',dict(kind=kind,reference=ref,sha=sha,blob_id=bid,uploaded_by=who),kind+':'+sha);audit(c,who,'statutory.document.upload',e['id']);return e
    @app.post('/api/statutory/rules')
    def prepare_rule(r:Request,d:dict):
        who=actor(r)
        with tx() as c:return new_rule(c,d,who)
    @app.post('/api/statutory/rules/{id}/decision')
    def review_rule(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_rule',id)
            if d.get('decision')=='approve':
                evidence(c,row['document_id'],'rule')
                if any(x['id']!=id and x['status']=='approved' and x['kind']==row['kind'] and x['code']==row['code'] and x['start']<=row['end'] and row['start']<=x['end'] for x in all_of(c,'statutory_rule')):raise Invalid('Overlapping approved rule interval.')
            return decide(c,row,d,who,'statutory_rule')
    @app.post('/api/statutory/assessments')
    def assess(r:Request,d:dict):
        who=actor(r);confirm(d)
        with tx() as c:
            inv=a.must(c,'invoice',d.get('invoice_id'));values=assessment(c,inv,d,issuer());sha=fingerprint(values)
            if by_ref(c,'statutory_assessment',sha):raise Invalid('Identical assessment already exists.')
            row=add(c,'statutory_assessment',dict(**values,sha=sha,status='pending',prepared_by=who,reason=clean(d.get('reason',''),800)),sha);audit(c,who,'statutory.assessment.prepare',row['id']);return row
    @app.post('/api/statutory/assessments/{id}/decision')
    def review_assessment(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_assessment',id)
            if d.get('decision')=='approve':
                inv=a.must(c,'invoice',row['invoice_id']);values=assessment(c,inv,{**row,'scope':'domestic_forward_charge_non_sez'},issuer())
                if fingerprint(values)!=row['sha']:raise Invalid('Invoice or evidence changed; prepare a new assessment.')
            return decide(c,row,d,who,'statutory_assessment')
    @app.post('/api/statutory/external-sales')
    def prepare_external_sale(r:Request,d:dict):
        who=actor(r);confirm(d)
        with tx() as c:
            x=add(c,'statutory_external_sale',dict(**external_sale(c,d,issuer(),now()),status='pending',prepared_by=who));audit(c,who,'statutory.external_sale.prepare',x['id']);return x
    @app.post('/api/statutory/external-sales/{id}/decision')
    def review_external_sale(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_external_sale',id)
            if d.get('decision')=='approve':
                if not a.issuer_ready():raise Invalid('Issuer legal particulars must be configured.')
                facts=external_sale(c,row,issuer(),now(),exclude=id,stored=True)
                if any(row[k]!=v for k,v in facts.items()):raise Invalid('Source facts changed; prepare a new review.')
            decide(c,row,d,who,'statutory_external_sale')
            if row['status']=='approved':
                inv=a.must(c,'invoice',row['invoice_id']);e=evidence(c,row['document_id'],'customer_invoice');inv.update(status='issued',pdf_id=e['blob_id'],external_source_sha=e['sha'],external_sale_id=id,issuance_mode='externally_issued_document',gst_components={k:row['amounts'][k] for k in ('cgst','sgst','igst')})
                j=books.invoice(c,inv,who);save(c,'invoice',inv);row['journal_id']=j['id'];save(c,'statutory_external_sale',row);audit(c,who,'invoice.external_capture',inv['id'])
            return row
    @app.post('/api/statutory/purchases')
    def prepare_purchase(r:Request,d:dict):
        who=actor(r)
        with tx() as c:
            row=add(c,'statutory_purchase',dict(**purchase(c,d,issuer(),now()),prepared_by=who));audit(c,who,'statutory.purchase.prepare',row['id']);return row
    @app.post('/api/statutory/purchases/{id}/decision')
    def review_purchase(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_purchase',id);decide(c,row,d,who,'statutory_purchase')
            if row['status']=='approved':
                e=evidence(c,row['document_id'],'supplier_invoice');v=a.must(c,'vendor',row['vendor_id']);gr=rule(c,row['gst_rule_id'],'gst',row['date'])
                if e['sha']!=row['document_sha'] or v['status']!='active' or gstin(issuer())!=row['recipient_gstin'] or gst_amount(row['base'],gr['rate'],row['supplier_gstin'][:2],row['place_of_supply'])!=row['gst']:raise Invalid('Purchase facts changed; review again.')
                if by_ref(c,'vendor_bill',row['vendor_key']):raise Invalid('Supplier invoice already booked.')
                withheld=row.get('withheld',0)
                if withheld:
                    tr=rule(c,row['tds_rule_id'],'tds',row['date']);we=evidence(c,row['tds_document_id'],'withholding')
                    if we['sha']!=row['tds_document_sha'] or tr['act']!=row['tds_act'] or tr['code']!=row['tds_code'] or tr['basis']!=row['tds_basis'] or tr['rate']!=row['tds_rate'] or pct(row['base'] if tr['basis']=='taxable_value' else row['gross'],tr['rate'])!=withheld:raise Invalid('Withholding facts changed; review again.')
                b=add(c,'vendor_bill',dict(vendor_id=v['id'],vendor_name=v['name'],reference=row['reference'],date=row['date'],due_date=row['due_date'],amount=row['gross'],withheld=withheld,balance=row['gross']-withheld,description=row['description'],evidence='Reviewed supplier document '+e['sha'],tax_treatment='gst_gross_expensed_pending_itc',status='open',statutory_purchase_id=id),row['vendor_key'])
                j=books.post(c,'vendor_bill','vendor_bill:'+b['id'],row['date'],[books.line('5200',row['gross']),books.line('2100',credit=row['gross']-withheld,party=v['id']),books.line('2310',credit=withheld,party=v['id'])],who,'Reviewed supplier invoice '+row['reference']);row.update(bill_id=b['id'],journal_id=j['id']);save(c,'statutory_purchase',row)
            return row
    @app.post('/api/statutory/itc')
    def prepare_itc(r:Request,d:dict):
        who=actor(r);confirm(d);dt=actual(d.get('date'),now())
        with tx() as c:
            p=a.must(c,'statutory_purchase',d.get('purchase_id'));e=evidence(c,d.get('document_id'),'gstr2b')
            if p['status']!='approved' or dt<p['date'] or not p['gst']['total'] or money(d.get('amount'))!=p['gst']['total']:raise Invalid('Only full GST amount for a posted purchase can be reviewed.')
            if any(x['purchase_id']==p['id'] and x['status']!='rejected' for x in all_of(c,'statutory_itc')):raise Invalid('ITC assessment already exists.')
            if d.get('eligibility')!='reviewed_eligible' or d.get('supply_received') is not True or d.get('invoice_matched') is not True:raise Invalid('Independent evidence of supply, document match and reviewed legal eligibility required.')
            row=add(c,'statutory_itc',dict(purchase_id=p['id'],date=dt,amount=p['gst']['total'],components=p['gst'],document_id=e['id'],document_sha=e['sha'],eligibility_basis=clean(d.get('eligibility_basis',''),800),status='pending',prepared_by=who));audit(c,who,'statutory.itc.prepare',row['id']);return row
    @app.post('/api/statutory/itc/{id}/decision')
    def review_itc(r:Request,id:str,d:dict):
        who=actor(r)
        with tx() as c:
            row=a.must(c,'statutory_itc',id);decide(c,row,d,who,'statutory_itc')
            if row['status']=='approved':
                p=a.must(c,'statutory_purchase',row['purchase_id']);e=evidence(c,row['document_id'],'gstr2b')
                if p['status']!='approved' or row['amount']!=p['gst']['total'] or e['sha']!=row['document_sha'] or any(x['id']!=id and x['purchase_id']==p['id'] and x['status']=='approved' for x in all_of(c,'statutory_itc')):raise Invalid('ITC record no longer qualifies for book reclassification.')
                j=books.post(c,'itc_reclass','itc_reclass:'+p['id'],row['date'],[books.line('1220',row['amount']),books.line('5200',credit=row['amount'])],who,'Reviewed book ITC reclassification / not statutory claim');row['journal_id']=j['id'];save(c,'statutory_itc',row)
            return row
