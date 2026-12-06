"""R11 synthetic source-to-review, purchase-to-ledger, and denial tests."""
import os,tempfile,hashlib,re,io
from datetime import date
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='a'*64,ADMIN_EMAIL='tax-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test only',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F',ISSUER_GSTIN='27ABCDE1234F1Z5')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-owner-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from docx import Document
from pypdf import PdfWriter
import app as a,statutory,books
from store import tx,all_of,by_ref,save,by_id

def test_statutory(monkeypatch):
    monkeypatch.setattr(a,'today',lambda:date(2026,12,4));sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args));now='2026-12-04'
    def sign(c,addr,password):
        assert c.post('/api/auth/start',json={'email':addr,'password':password}).status_code==200
        assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)}).status_code==200
        return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    c=TestClient(a.app);h=sign(c,a.ADMIN,pw)
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json=d);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    staff=post('identity/staff',dict(name='Independent synthetic administrator',email='tax-reviewer@example.test',role='administrator',confirm=True));r=TestClient(a.app);rh=sign(r,staff['staff']['email'],staff['temporary_password']);post('identity/password',dict(current_password=staff['temporary_password'],password='personal-synthetic-password'),client=r,headers=rh);rh=sign(r,staff['staff']['email'],'personal-synthetic-password')
    def doc(kind,label):
        b=io.BytesIO();w=PdfWriter();w.add_blank_page(width=100,height=100);w.add_metadata({'/Title':'Synthetic only / '+label});w.write(b)
        response=c.post('/api/statutory/documents',headers=h,data={'kind':kind,'reference':label},files={'file':('synthetic.pdf',b.getvalue(),'application/pdf')});assert response.status_code==200,response.text;return response.json()
    src=doc('rule','Illustrative approved rate source; not law');authority='Synthetic fixture only, not statutory rate advice'
    g=dict(confirm=True,kind='gst',code='998311',start='2026-04-01',end='2027-03-31',rate='18',authority=authority,reason='Test-only rate',document_id=src['id'])
    t=dict(**{**g,'kind':'tds','code':'TEST-TABLE-ITEM','rate':'1','basis':'taxable_value'})
    def decision(kind,id,status=200,client=r,headers=rh,choice='approve'):return post('statutory/'+kind+'/'+id+'/decision',dict(confirm=True,decision=choice,note='Independent synthetic evidence review'),status,client,headers)
    gst=post('statutory/rules',g);decision('rules',gst['id'],403,c,h);decision('rules',gst['id']);overlap=post('statutory/rules',g);decision('rules',overlap['id'],422);decision('rules',overlap['id'],choice='reject')
    post('statutory/rules',{**t,'start':'2026-03-01'},422);tds=post('statutory/rules',t);decision('rules',tds['id']);old=post('statutory/rules',{**t,'start':'2026-03-01','end':'2026-03-31'});decision('rules',old['id']);assert old['act'].endswith('1961') and tds['act'].endswith('2025')
    assert statutory.withholding_trigger('2026-04-01','2026-03-31')=='2026-03-31'
    assert statutory.gst_amount(100000,1800,'27','27')==dict(cgst=9000,sgst=9000,igst=0,total=18000)
    assert statutory.gst_amount(100000,1800,'27','09')['igst']==18000
    with tx() as db:assert not all_of(db,'journal')
    # Real contract onboarding and draft route; no arbitrary ledger writes.
    quotes={'party':'Synthetic service agreement for domestic B2B','fee':'Approved professional fee INR 1000','duration':'Service period December 2026','billing':'Issue single invoice for service'};d=Document()
    for q in quotes.values():d.add_paragraph(q)
    b=io.BytesIO();d.save(b);res=c.post('/api/contracts',headers=h,files={'file':('contract.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert res.status_code==200,res.text
    cl=post('clients',dict(contract_id=res.json()['id'],name='Synthetic customer',email='customer@example.test',gstin='27FGHIJ1234K1Z5',address='Synthetic address',place_of_supply='27',gst_type='intra',sac='998311',base='1000',gst_rate='18',tds_rate='1',tax_basis='Synthetic review',start='2026-12-01',end='2026-12-31',frequency='once',months=[],billing_day=1,due_days=0,description='Test service',approved=True,evidence={k:dict(page=1,quote=v) for k,v in quotes.items()}))
    inv=post('invoices',dict(client_id=cl['id'],issue_date=now,due_date=now,period='December 2026'))
    ad=dict(confirm=True,invoice_id=inv['id'],scope='domestic_forward_charge_non_sez',place_of_supply='27',gst_rule_id=gst['id'],tds_rule_id=tds['id'],tds_credit_date=now,tds_payment_date='2026-12-15',reason='Expected withholding reviewed; actual deduction not verified')
    post('statutory/assessments',{**ad,'scope':'export'},422);post('statutory/assessments',{**ad,'place_of_supply':'09'},422);post('statutory/assessments',{**ad,'tds_rule_id':old['id']},422)
    assess=post('statutory/assessments',ad);assert assess['gst']['cgst']==assess['gst']['sgst']==9000 and assess['expected_tds']==1000 and assess['expected_net']==117000
    decision('assessments',assess['id'],403,c,h);decision('assessments',assess['id']);post('statutory/assessments',ad,422)
    post('invoices/'+inv['id']+'/issue',dict(confirm=True),422)
    # Approved source assessment is not a statutory issue or ledger posting.
    with tx() as db:assert not all_of(db,'journal') and by_id(db,'invoice',inv['id'])['status']=='draft'
    vendor=post('vendors',dict(name='Synthetic supplier',reference='V1',email='vendor@example.test',legal_reference='Verified test identity',confirm=True));sup=doc('supplier_invoice','Synthetic supplier bill');two=doc('gstr2b','Synthetic 2B evidence')
    pd=dict(confirm=True,vendor_id=vendor['id'],reference='V-2026-1',date=now,due_date=now,supplier_gstin='09KLMNO1234P1Z5',place_of_supply='27',gst_rule_id=gst['id'],base='1000',cgst='0',sgst='0',igst='180',document_id=sup['id'],scope='domestic_forward_charge_non_sez',withholding='reviewed_no_tds',withholding_basis='No withholding applicable in this synthetic purchase',description='Test purchase')
    post('statutory/purchases',{**pd,'igst':'179'},422);post('statutory/purchases',{**pd,'withholding':'tds'},422);purchase=post('statutory/purchases',pd);post('statutory/purchases',pd,422);decision('purchases',purchase['id'],403,c,h)
    with tx() as db:assert not all_of(db,'vendor_bill')
    purchase=decision('purchases',purchase['id']);decision('purchases',purchase['id'],422)
    with tx() as db:
        j=by_ref(db,'journal','vendor_bill:'+purchase['bill_id']);assert j['total']==118000;assert books.statements(db,now,now)['pnl']['expenses']==118000
    it=dict(confirm=True,purchase_id=purchase['id'],date=now,amount='180',document_id=two['id'],eligibility='reviewed_eligible',supply_received=True,invoice_matched=True,eligibility_basis='Synthetic review only; no actual tax claim')
    post('statutory/itc',{**it,'supply_received':False},422);post('statutory/itc',{**it,'amount':'179'},422);p=post('statutory/itc',it);decision('itc',p['id'],403,c,h);p=decision('itc',p['id']);post('statutory/itc',it,422)
    with tx() as db:
        report=books.statements(db,now,now);tb={x['account']:x['closing'] for x in report['trial_balance']};assert tb['1220']==18000 and tb['2100']==-118000 and tb['5200']==100000;assert report['balance_sheet']['balanced'] and report['debits']==report['credits']==136000
    cfo=c.get('/api/cfo/monthly?month=2026-12').json();assert cfo['payable_control']['reconciled'] and cfo['statutory_book_summary']['book_itc_reclassified']['igst']==18000
    # Real payable workflow remains connected and cannot overpay.
    post('payables/payments',dict(bill_id=purchase['bill_id'],date=now,amount='1181',reference='synthetic-too-much',evidence='test only',confirm=True),422)
    post('payables/payments',dict(bill_id=purchase['bill_id'],date=now,amount='500',reference='synthetic-partial',evidence='test only',confirm=True))
    with tx() as db:assert by_id(db,'vendor_bill',purchase['bill_id'])['balance']==68000
    prior=doc('supplier_invoice','Synthetic pending prior month bill')
    pending=post('statutory/purchases',{**pd,'reference':'V-PRIOR','date':'2026-11-30','document_id':prior['id']})
    close=c.get('/api/controls/close?month=2026-11').json();assert any('Statutory accounting review' in x for x in close['blockers'])
    decision('purchases',pending['id'],choice='reject')
    assert not any('Statutory accounting review' in x for x in c.get('/api/controls/close?month=2026-11').json()['blockers'])
    assert TestClient(a.app).get('/api/statutory').status_code==401
    post('statutory/rules',g,403,c,{})
    assert c.get('/api/statutory').json()['qualification'].startswith('Reviewed domestic')
    # R19 records an already issued external document with the reserved reference.
    from weasyprint import HTML
    from html import escape
    pdf=HTML(string='<h1>SYNTHETIC TEST ONLY / NOT A TAX INVOICE</h1>'+''.join('<p>'+escape(x)+'</p>' for x in [inv['ref'],assess['supplier_gstin'],assess['recipient_gstin'],'Taxable 1000.00 / CGST 90.00 / SGST 90.00 / Total 1180.00'])).write_pdf()
    up=c.post('/api/statutory/documents',headers=h,data={'kind':'customer_invoice','reference':inv['ref']},files={'file':('test.pdf',pdf,'application/pdf')});assert up.status_code==200,up.text
    sale=dict(confirm=True,assessment_id=assess['id'],document_id=up.json()['id'],invoice_ref=inv['ref'],base='1000',cgst='90',sgst='90',igst='0',gross='1180',source_reviewed=True,external_issuance_evidence='Synthetic fixture review; no real external issuance or government verification',reason='Record original test document')
    post('statutory/external-sales',{**sale,'cgst':'91'},422);post('statutory/external-sales',{**sale,'invoice_ref':'WRONG'},422);post('statutory/external-sales',{**sale,'source_reviewed':False},422)
    pending=post('statutory/external-sales',sale);post('statutory/external-sales',sale,422);decision('external-sales',pending['id'],403,c,h)
    n=len(sent)
    with tx() as db:assert by_id(db,'invoice',inv['id'])['status']=='draft' and not by_ref(db,'journal','invoice:'+inv['id'])
    decision('external-sales',pending['id']);assert len(sent)==n;assert c.get('/api/invoices/'+inv['id']+'/pdf').content==pdf;post('statutory/external-sales',sale,422);post('invoices/'+inv['id']+'/issue',dict(confirm=True),422)
    with tx() as db:
        original=by_id(db,'invoice',inv['id']);assert original['status']=='issued' and original['issuance_mode']=='externally_issued_document' and original['gst_components']==dict(cgst=9000,sgst=9000,igst=0)
        assert original['balance']==118000 and by_ref(db,'journal','invoice:'+inv['id'])['total']==118000
        trial={x['account']:x['closing'] for x in books.statements(db,now,now)['trial_balance']};assert trial['2300']==-18000 and trial['2200']==-100000 and trial['1200']==118000
    cfo=c.get('/api/cfo/monthly?month=2026-12').json();assert cfo['ar_control']['reconciled'] and cfo['statutory_book_summary']['externally_recorded_sales_gst']==dict(cgst=9000,sgst=9000,igst=0,total=18000)
