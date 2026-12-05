"""R13 synthetic, source-backed asset lifecycle and INR bank isolation tests."""
import os,tempfile,hashlib,re,io
from datetime import date
os.environ.update(DATA_DIR=tempfile.mkdtemp(),COOKIE_SECURE='0',SESSION_KEY='b'*64,ADMIN_EMAIL='r13-owner@example.test',APP_ENV='development',SCHEDULER_ENABLED='0',AUTOMATION_ENABLED='0',ISSUER_NAME='Synthetic issuer',ISSUER_ADDRESS='Test only',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='ABCDE1234F')
os.environ.pop('DATABASE_URL',None)
pw='synthetic-owner-password';salt=b'8'*16;os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
from fixture_database import configure
configure()
from fastapi.testclient import TestClient
from pypdf import PdfWriter
import app as a,books,treasury,controls
from store import tx,all_of,by_ref,by_id


def test_asset_and_multi_bank(monkeypatch):
    monkeypatch.setattr(a,'today',lambda:date(2026,12,5));sent=[];monkeypatch.setattr(a.mail,'configured',lambda:True);monkeypatch.setattr(a.mail,'send',lambda *args,**kw:sent.append(args))
    def sign(c,addr,password):
        assert c.post('/api/auth/start',json={'email':addr,'password':password}).status_code==200
        assert c.post('/api/auth/verify',json={'code':re.search(r'\b(\d{6})\b',sent[-1][2]).group(1)}).status_code==200
        return {'X-CSRF-Token':c.get('/api/session').json()['csrf']}
    c=TestClient(a.app);h=sign(c,a.ADMIN,pw)
    def post(path,d,status=200,client=c,headers=h):
        r=client.post('/api/'+path,headers=headers,json={'confirm':True,**d});assert r.status_code==status,(path,r.status_code,r.text);return r.json()
    staff=post('identity/staff',dict(name='Independent synthetic administrator',email='r13-reviewer@example.test',role='administrator'));r=TestClient(a.app);rh=sign(r,staff['staff']['email'],staff['temporary_password']);post('identity/password',dict(current_password=staff['temporary_password'],password='personal-synthetic-password'),client=r,headers=rh);rh=sign(r,staff['staff']['email'],'personal-synthetic-password')
    def doc(kind,label):
        b=io.BytesIO();w=PdfWriter();w.add_blank_page(width=100,height=100);w.add_metadata({'/Title':'Synthetic only / '+label});w.write(b)
        res=c.post('/api/statutory/documents',headers=h,data={'kind':kind,'reference':label},files={'file':('synthetic.pdf',b.getvalue(),'application/pdf')});assert res.status_code==200,res.text;return res.json()
    def review(d):return post('treasury/reviews',d)
    def decide(q,status=200,client=r,headers=rh,choice='approve'):return post('treasury/reviews/'+q['id']+'/decision',dict(decision=choice,note='Independent synthetic review'),status,client,headers)
    def state():return c.get('/api/treasury').json()
    def line(code,ref):return next(x for x in state()['lines'] if x['account']==code and x['reference']==ref)['id']
    def prep(kind,date,**kw):return dict(kind=kind,date=date,reason='Synthetic reviewed source',**kw)
    def book(month):return c.get('/api/cfo/monthly?month='+month).json()
    post('books/journal',dict(date='2026-09-30',reference='OPEN',memo='Reviewed synthetic capital',flow='financing',lines=[dict(account='1100',debit='10000'),dict(account='3100',credit='10000')]))
    # Secondary accounts may be assigned once; the primary remains compatible.
    p=dict(account='1141',label='Reserve bank • 1234',alias='reserve-1234',evidence='Reviewed synthetic statement identity')
    post('treasury/accounts',p);post('treasury/accounts',p,422);post('treasury/accounts',{**p,'account':'1142'},422)
    post('treasury/accounts',{**p,'account':'1142','alias':'expense-5678','label':'Expenses bank • 5678'})
    post('books/journal',dict(date='2026-10-01',reference='BYPASS',memo='Forbidden direct control posting',flow='financing',lines=[dict(account='1141',debit='1'),dict(account='3100',credit='1')]),422)
    hdr='date,reference,credit,debit,description\n'
    prim=hdr+'2026-10-01,SAME-REF,0,5000,Transfer out\n'
    sec=hdr+'2026-10-01,SAME-REF,5000,0,Transfer in\n2026-10-01,ASSET-1,0,1200,Purchase\n2026-12-03,SALE-1,800,0,Disposal\n2026-12-04,EXP-1,0,100,Expense\n'
    post('banking/import',dict(source='Synthetic primary statement',csv=prim));x=post('treasury/import',dict(account='1141',source='Synthetic secondary statement',csv=sec));assert post('treasury/import',dict(account='1141',source='Duplicate upload',csv=sec))['id']==x['id']
    post('treasury/import',dict(account='1141',source='Conflicting reference',csv=sec.replace('5000,0','5001,0')),422)
    post('treasury/import',dict(account='1143',source='Unmapped',csv=sec),422)
    # Wrong direction / mismatching date rejected. Proposals do not post until independent approval.
    t=prep('transfer','2026-10-01',debit_line_id=line('1100','SAME-REF'),credit_line_id=line('1141','SAME-REF'))
    post('treasury/reviews',{**t,'credit_line_id':line('1141','ASSET-1')},422);q=review(t);post('treasury/reviews',t,422);decide(q,403,c,h);decide(q);decide(q,422)
    assert book('2026-10')['cash_flow']['closing']==1000000
    # Asset capitalisation consumes distinct cash evidence, not an existing expense or invoice.
    d=doc('asset_purchase','Reviewed synthetic laptop purchase');acq=prep('acquire','2026-10-01',line_id=line('1141','ASSET-1'),document_id=d['id'],tag='FA-001',name='Synthetic equipment',category='IT equipment',cost='1200',residual='120',months=12,in_service='2026-10-01',no_tax_or_withholding=True)
    post('treasury/reviews',{**acq,'no_tax_or_withholding':False},422);post('treasury/reviews',{**acq,'cost':'1201'},422);asset=review(acq);decide(asset);post('treasury/reviews',acq,422)
    oct=book('2026-10');assert oct['asset_treasury']['net_book_value']==120000 and oct['asset_treasury']['unposted_depreciation']==9000 and oct['cash_flow']['investing']==-120000
    with tx() as db:assert 'Completed asset depreciation months remain unposted.' in controls.close_review(db,'2026-10','2026-12-05')['blockers']
    dep=prep('depreciate','2026-10-31',asset_id=asset['id']);post('treasury/reviews',{**dep,'date':'2026-11-30'},422);post('treasury/reviews',{**dep,'date':'2026-10-30'},422);decide(review(dep));post('treasury/reviews',dep,422)
    assert book('2026-10')['asset_treasury']['net_book_value']==111000
    sd=doc('asset_disposal','Reviewed synthetic sale');dis=prep('dispose','2026-12-03',asset_id=asset['id'],document_id=sd['id'],proceeds='800',line_id=line('1141','SALE-1'),no_tax_or_withholding=True);post('treasury/reviews',dis,422)
    decide(review({**dep,'date':'2026-11-30'}));nov=book('2026-11');assert nov['asset_treasury']['net_book_value']==102000 and nov['asset_treasury']['period_depreciation']==9000 and nov['asset_treasury']['unposted_depreciation']==0
    decide(review(dis));post('treasury/reviews',dis,422);assert book('2026-11')['asset_treasury']['net_book_value']==102000
    # Secondary-bank reconciliation of an existing clearing journal, exactly once.
    post('expenses',dict(date='2026-12-04',amount='100',description='Synthetic operating expense',vendor='Synthetic vendor',category='Operations',reference='Expense-1',evidence='Synthetic'))
    j=next(x for x in state()['clearing'] if x['net']==-10000);mt=prep('match','2026-12-04',line_id=line('1141','EXP-1'),journal_id=j['id']);decide(review(mt));post('treasury/reviews',mt,422)
    dec=book('2026-12');s=dec['asset_treasury'];tb={x['account']:x['closing'] for x in dec['trial_balance']}
    assert s['net_book_value']==0 and s['asset_controls']['cost']['reconciled'] and s['asset_controls']['accumulated']['reconciled'] and s['assets'][0]['status']=='disposed'
    assert tb['1500']==tb['1590']==tb['1120']==0 and tb['5410']==22000 and tb['1141']==450000 and tb['1100']==500000
    assert dec['cash_flow']['investing']==80000 and dec['cash_flow']['operating']==-10000 and dec['cash_flow']['closing']==950000 and dec['balance_sheet']['balanced']
    assert all(x['unmatched_lines']==0 for x in s['banks'])
    with tx() as db:
        assert not controls.close_review(db,'2026-11','2026-12-05')['blockers']
        assert len([x for x in all_of(db,'journal') if x['source']=='treasury_transfer'])==1
    assert TestClient(a.app).get('/api/treasury').status_code==401
    post('treasury/reviews',t,403,c,{})


def test_depreciation_rounding():
    f=dict(cost=1001,residual=100,months=7,in_service='2026-10-12');first=treasury.first_month(f['in_service']);assert treasury.target(f,first-1)==0 and treasury.target(f,first+6)==901 and treasury.target(f,first+100)==901
    values=[treasury.target(f,m)-treasury.target(f,m-1) for m in range(first,first+7)];assert sum(values)==901 and min(values)>0 and max(values)-min(values)<=1
