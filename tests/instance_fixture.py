"""Synthetic process-level integration driver; never import into the main pytest interpreter."""
import os, sys, json, io, re, hashlib
from pathlib import Path
from datetime import date
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import insert,update,delete,select
from sqlalchemy.exc import DBAPIError
os.environ.update(ADMIN_EMAIL='owner@example.test',SESSION_KEY='b'*64,COOKIE_SECURE='0',ISSUER_NAME='Synthetic '+os.environ['HCF_ENTITY_ID'],ISSUER_ADDRESS='Synthetic address',ISSUER_EMAIL='billing@example.test',ISSUER_PAN='FIXTURE',INVOICE_START='1')
pw='synthetic-only-password';salt=b'8'*16
os.environ['ADMIN_PASSWORD_HASH']=salt.hex()+':'+hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1).hex()
import app as a
from store import INSTANCE,tx,all_of,by_id,by_ref,records,blobs,journals,journal_lines,chart_accounts,binding_table,security,add,sec_get
import books
out=[];a.mail.configured=lambda:True;a.mail.send=lambda *args,**kw:out.append(args)
origin=INSTANCE.origin

def otp():return re.search(r'\b(\d{6})\b',out[-1][2]).group(1)
def sign(path,addr,pw=None):
    c=TestClient(a.app,base_url=origin);payload={'email':addr}
    if pw:payload['password']=pw
    r=c.post('/api/'+path+'/start',json=payload,headers={'Origin':origin});assert r.status_code==200,r.text
    r=c.post('/api/'+path+'/verify',json={'code':otp()},headers={'Origin':origin});assert r.status_code==200,r.text
    return c
owner=sign('auth',a.ADMIN,pw);session=owner.get('/api/session').json();assert session['instance']==INSTANCE.public()
h={'X-CSRF-Token':session['csrf'],'Origin':origin}
now=a.today().isoformat();month=now[:7]
def post(path,d,expected=200,c=owner,headers=h):
    r=c.post('/api/'+path,json=d,headers=headers);assert r.status_code==expected,(path,r.status_code,r.text);return r.json()
assert owner.get('/api/session',headers={'Host':'invalid.test','X-Forwarded-Host':INSTANCE.host}).status_code==421
assert owner.post('/api/books/journal',headers={**h,'Origin':'https://invalid.test'},json={}).status_code==403
assert owner.get('/api/state',headers={'X-Tenant':'other','X-Entity':'other'}).status_code==200
if sys.argv[1]=='second':
    prior=json.loads(Path(sys.argv[2]).read_text())
    # Explicitly replay real cookies from the first instance; same HMAC master secret and email.
    for name,path in [('hcf_session','state'),('hcf_customer','portal/state'),('hcf_people','people/state'),('hcf_accounts','accounts/state')]:
        c=TestClient(a.app,base_url=origin);r=c.get('/api/'+path,headers={'Cookie':name+'='+prior['tokens'][name]});assert r.status_code==401,(path,r.status_code,r.text)
    with tx() as c:
        assert not all_of(c,'client') and not all_of(c,'employee') and not all_of(c,'invoice') and not all_of(c,'journal') and not all_of(c,'cfo_snapshot')
        assert not by_id(c,'invoice',prior['invoice'])
        assert sec_get(c,'session:'+a.digest(prior['tokens']['hcf_session'])) is None
    assert owner.get('/api/files/'+prior['pdf']).status_code==404
    assert owner.get('/api/cfo/snapshots/'+prior['snapshot']+'.json').status_code==404
    assert owner.get('/api/invoices/'+prior['invoice']+'/pdf').status_code==404
    assert owner.get('/api/cfo/monthly',params={'month':month}).json()['cash_flow']['closing']==0
else:prior=None
# Same party emails and same source references in both entities, independent books.
doc=Document();quotes={'party':'Synthetic signed contract for entity test','fee':'Monthly professional fee INR 340000','duration':'Current month agreement','billing':'Recurring monthly billing','salary':'Gross salary INR 50000'}
for quote in quotes.values():doc.add_paragraph(quote)
b=io.BytesIO();doc.save(b)
r=owner.post('/api/contracts',headers=h,files={'file':('contract.docx',b.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});assert r.status_code==200,r.text
contract=r.json()['id'];ev=lambda *keys:{k:{'page':1,'quote':quotes[k]} for k in keys}
client=post('clients',dict(contract_id=contract,name='Same customer',email='client@example.test',base='340000',gst_rate='0',tds_rate='1',tax_basis='Synthetic no GST',start=month+'-01',end=a.month_date(month,31).isoformat(),frequency='recurring',months=[month],billing_day=int(now[-2:]),due_days=0,description='Synthetic services',approved=True,evidence=ev('party','fee','duration','billing')))
emp=post('employees',dict(contract_id=contract,name='Same employee',email='employee@example.test',gross='50000',start=month+'-01',approved=True,evidence=ev('party','salary','duration')))
inv=post('invoices',dict(client_id=client['id'],issue_date=now,due_date=now,period=month));inv=post('invoices/'+inv['id']+'/issue',{'confirm':True});assert inv['ref'].startswith(INSTANCE.document_series+'/INV/')
payment=post('payments',dict(invoice_id=inv['id'],amount='330000',tds='3400',received_date=now,mode='bank',reference='SAME-UTR'))
post('payments/'+payment['id']+'/confirm',{'confirm':True,'note':'Synthetic verification'})
capital='1000' if prior is None else '2000'
j=post('books/journal',dict(date=now,reference='SAME-JOURNAL',memo='Synthetic capital',flow='financing',confirm=True,lines=[{'account':'1100','debit':capital},{'account':'3100','credit':capital}]))
post('clients/'+client['id']+'/portal',{'enabled':True,'confirm':True});post('employees/'+emp['id']+'/portal',{'enabled':True,'confirm':True})
customer=sign('portal','client@example.test');people=sign('people','employee@example.test')
post('controls/accountants',{'name':'Same accountant','email':'accountant@example.test','start':month+'-01','end':now,'expires':now,'purpose':'Synthetic scope review','confirm':True})
accountant=sign('accounts','accountant@example.test')
pd=customer.get('/api/portal/state').json();assert pd['totals']['balance']==660000 and len(pd['invoices'])==1
assert people.get('/api/people/state').status_code==200
assert accountant.get('/api/accounts/state').status_code==200
assert customer.get('/api/portal/files/'+inv['pdf_id']).status_code==200
snapshot=post('cfo/snapshot',{'month':month,'confirm':True});report=owner.get('/api/cfo/snapshots/'+snapshot['id']+'.json').json()['data'];assert report['instance']==INSTANCE.public() and report['balance_sheet']['balanced'] and report['ar_control']['book']==660000 and report['cash_flow']['closing']==int(capital)*100
if prior:
    assert inv['id']!=prior['invoice'] and inv['ref']!=prior['ref']
    assert customer.get('/api/portal/files/'+prior['pdf']).status_code==404
# DB-level binding and tenant guards reject attempts to mix entity identifiers.
wrong='foreign-entity'
for table,values in [(records,dict(id='foreign',tenant=wrong,kind='client',ref='foreign',data={},created=1)),(blobs,dict(id='foreign',tenant=wrong,mime='text/plain',name='test',data=b'x')),(chart_accounts,dict(tenant=wrong,account='1100',name='x',type='asset',group_name='cash')),(journals,dict(id='foreign',tenant=wrong,ref='foreign',created=1,date=now,source='manual',total=1,actor='fixture',memo='test',flow='operating',sealed=False))]:
    try:
        with tx() as c:c.execute(insert(table).values(**values))
    except DBAPIError:pass
    else:raise AssertionError('Foreign entity SQL accepted: '+table.name)
for statement in (update(binding_table).values(entity_id='another'),delete(binding_table),update(records).where(records.c.id==client['id']).values(tenant=wrong)):
    try:
        with tx() as c:c.execute(statement)
    except DBAPIError:pass
    else:raise AssertionError('Binding modification allowed')
# These are ephemeral, synthetic session tokens, stored only in the temporary test directory.
result=dict(invoice=inv['id'],ref=inv['ref'],pdf=inv['pdf_id'],snapshot=snapshot['id'],tokens={k:c.cookies.get(k) for k,c in [('hcf_session',owner),('hcf_customer',customer),('hcf_people',people),('hcf_accounts',accountant)]})
assert all(result['tokens'].values()),result.keys()
Path(sys.argv[3]).write_text(json.dumps(result));print('entity workflow: invoice, payment, journals, portals, CFO and DB guards PASS')
