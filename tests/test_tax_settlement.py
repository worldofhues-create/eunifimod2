"""Synthetic R12 tax subledger, bank evidence, approval and as-of tests."""
import os,tempfile,hashlib,re,io
from datetime import date
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='a'*64,ADMIN_EMAIL='r12-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test only',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F',ISSUER_GSTIN='27ABCDE1234F1Z5')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-owner-password';salt=b'9'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from pypdf import PdfWriter
import app as a,books,tax_settlement,controls
from store import tx,all_of,by_ref,by_id


def test_tax_settlement(monkeypatch):
    monkeypatch.setattr(a,'today',lambda:date(2026,12,4));sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args));now='2026-12-04'
    def sign(c,addr,password):
        assert c.post('/api/auth/start',json={'email':addr,'password':password}).status_code==200
        assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)}).status_code==200
        return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    c=TestClient(a.app);h=sign(c,a.ADMIN,pw)
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json=d);assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    staff=post('identity/staff',dict(name='Independent synthetic administrator',email='r12-reviewer@example.test',role='administrator',confirm=True));r=TestClient(a.app);rh=sign(r,staff['staff']['email'],staff['temporary_password']);post('identity/password',dict(current_password=staff['temporary_password'],password='personal-synthetic-password'),client=r,headers=rh);rh=sign(r,staff['staff']['email'],'personal-synthetic-password')
    def doc(kind,label):
        b=io.BytesIO();w=PdfWriter();w.add_blank_page(width=100,height=100);w.add_metadata({'/Title':'Synthetic only / '+label});w.write(b)
        res=c.post('/api/statutory/documents',headers=h,data={'kind':kind,'reference':label},files={'file':('synthetic.pdf',b.getvalue(),'application/pdf')});assert res.status_code==200,res.text;return res.json()
    def decide(kind,id,status=200,client=r,headers=rh,choice='approve'):return post('statutory/'+kind+'/'+id+'/decision',dict(confirm=True,decision=choice,note='Independent synthetic review'),status,client,headers)
    src=doc('rule','Illustrative rate source only; not law');g=dict(confirm=True,kind='gst',code='998311',start='2026-04-01',end='2027-03-31',rate='18',authority='Synthetic only',reason='Synthetic test',document_id=src['id']);gst=post('statutory/rules',g);decide('rules',gst['id']);tds=post('statutory/rules',{**g,'kind':'tds','code':'TEST','rate':'10','basis':'taxable_value'});decide('rules',tds['id'])
    vendor=post('vendors',dict(name='Synthetic supplier',reference='V1',email='vendor@example.test',legal_reference='Synthetic identity',confirm=True));w=doc('withholding','Reviewed synthetic deduction');s=doc('supplier_invoice','Synthetic bill 1')
    pd=dict(confirm=True,vendor_id=vendor['id'],reference='BILL-1',date='2026-11-30',due_date=now,supplier_gstin='27KLMNO1234P1Z5',supplier_pan='KLMNO1234P',place_of_supply='27',gst_rule_id=gst['id'],base='1000',cgst='90',sgst='90',igst='0',document_id=s['id'],scope='domestic_forward_charge_non_sez',withholding='reviewed_tds_at_credit',withholding_basis='Test applicability; no actual statutory determination',description='Synthetic service',tds_rule_id=tds['id'],tds_amount='100',tds_document_id=w['id'],tds_deposit_due='2026-12-02',no_earlier_credit_or_payment=True,applicability_reviewed=True)
    for change in ({'no_earlier_credit_or_payment':False},{'applicability_reviewed':False},{'supplier_pan':'ABCDE1234F'},{'tds_amount':'99'},{'tds_deposit_due':'2026-11-29'}):post('statutory/purchases',{**pd,**change},422)
    p=post('statutory/purchases',pd);decide('purchases',p['id'],403,c,h)
    with tx() as db:assert not all_of(db,'journal')
    p=decide('purchases',p['id']);assert p['withheld']==10000
    # Second bill, same category; combined challan plus later partial payment.
    s2=doc('supplier_invoice','Synthetic bill 2');p2=post('statutory/purchases',{**pd,'reference':'BILL-2','document_id':s2['id'],'base':'200','cgst':'18','sgst':'18','tds_amount':'20'});p2=decide('purchases',p2['id'])
    with tx() as db:
        assert by_id(db,'vendor_bill',p['bill_id'])['balance']==108000
        st=books.statements(db,'2026-11-01','2026-11-30');tb={x['account']:x['closing'] for x in st['trial_balance']};assert tb['2100']==-129600 and tb['2310']==-12000 and tb['5200']==141600
        assert controls.close_review(db,'2026-11',now)['blockers']==[]
    post('payables/payments',dict(bill_id=p['bill_id'],date=now,amount='1081',reference='too-much',evidence='Test',confirm=True),422)
    post('payables/payments',dict(bill_id=p['bill_id'],date=now,amount='1080',reference='vendor-net',evidence='Test',confirm=True))
    two=doc('gstr2b','Synthetic matching record');it=post('statutory/itc',dict(confirm=True,purchase_id=p['id'],date='2026-11-30',amount='180',document_id=two['id'],eligibility='reviewed_eligible',supply_received=True,invoice_matched=True,eligibility_basis='Synthetic only'));it=decide('itc',it['id']);rv=doc('itc_reversal','Synthetic loss of eligibility')
    rev=dict(confirm=True,itc_id=it['id'],date=now,document_id=rv['id'],cgst='30',sgst='30',igst='0',reason='Reviewed book adjustment only')
    post('statutory/itc-reversals',{**rev,'igst':'1'},422);post('statutory/itc-reversals',{**rev,'cgst':'91'},422)
    q=post('statutory/itc-reversals',rev);decide('itc-reversals',q['id'],403,c,h);decide('itc-reversals',q['id']);post('statutory/itc-reversals',rev,422)
    rv2=doc('itc_reversal','Second adjustment');post('statutory/itc-reversals',{**rev,'document_id':rv2['id'],'cgst':'61'},422)
    # Actual imported bank evidence; partial deposit and combined allocation.
    csv='date,reference,credit,debit,description\n2026-12-04,TDS-A,0,90,Synthetic challan\n2026-12-04,TDS-B,0,30,Synthetic challan\n2026-12-04,VENDOR-A,0,1080,Synthetic payment\n'
    post('banking/import',dict(source='Synthetic primary statement',csv=csv,confirm=True));lines={x['reference']:x for x in c.get('/api/banking').json()['lines']}
    challan=doc('tds_challan','Synthetic challan A');d=dict(confirm=True,date=now,reference='CH-A',document_id=challan['id'],bank_line_id=lines['TDS-A']['id'],allocations=[dict(purchase_id=p['id'],amount='70'),dict(purchase_id=p2['id'],amount='20')],reason='Reviewed principal-only payment')
    post('statutory/deposits',{**d,'allocations':[dict(purchase_id=p['id'],amount='91')]},422);post('statutory/deposits',{**d,'allocations':[dict(purchase_id=p2['id'],amount='90')]},422)
    dep=post('statutory/deposits',d);post('statutory/deposits',d,422);decide('deposits',dep['id'],403,c,h)
    with tx() as db:assert tax_settlement.balance_summary(db,'2026-12-01',now)['tds_open']==12000
    dep=decide('deposits',dep['id']);decide('deposits',dep['id'],422);assert dep['amount']==9000
    mid=c.get('/api/cfo/monthly?month=2026-12').json();assert mid['statutory_book_summary']['tds_open']==3000 and mid['statutory_book_summary']['tds_overdue']==3000 and mid['payable_control']['reconciled']
    challan2=doc('tds_challan','Synthetic challan B');d2={**d,'reference':'CH-B','document_id':challan2['id'],'bank_line_id':lines['TDS-B']['id'],'allocations':[dict(purchase_id=p['id'],amount='30')]};dep2=post('statutory/deposits',d2);decide('deposits',dep2['id'])
    # Vendor bank movement remains separately reconciled.
    with tx() as db:j=next(j for j in all_of(db,'journal') if j['source']=='vendor_payment')
    post('banking/match',dict(confirm=True,line_id=lines['VENDOR-A']['id'],journal_id=j['id']))
    old=c.get('/api/cfo/monthly?month=2026-11').json();assert old['payable_control']['book']==129600 and old['statutory_book_summary']['tds_open']==12000 and old['statutory_book_summary']['itc_control']['book']==18000
    cur=c.get('/api/cfo/monthly?month=2026-12').json();ss=cur['statutory_book_summary'];assert ss['tds_open']==0 and ss['tds_deposited']==12000 and ss['tds_control']['reconciled'] and ss['itc_control']==dict(book=12000,subledger=12000,reconciled=True) and ss['itc_reversed']['total']==6000 and cur['payable_control']['book']==21600 and cur['payable_control']['reconciled'] and cur['balance_sheet']['balanced'] and cur['cash_flow']['unmapped']==0
    with tx() as db:assert len([x for x in all_of(db,'bank_line') if x['status']=='matched'])==3;assert controls.close_review(db,'2026-11',now)['blockers']==[]
    # Unauthenticated and no-CSRF access rejected.
    assert TestClient(a.app).get('/api/statutory/settlement-state').status_code==401
    post('statutory/deposits',d,403,c,{})
