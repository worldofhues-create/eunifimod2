from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import date, timedelta
from calendar import monthrange
import re

class Invalid(ValueError): pass

def money(v):
    try:
        x=Decimal(str(v))
        if not x.is_finite() or x<0 or x>Decimal('10000000000') or x!=x.quantize(Decimal('.01')): raise Invalid('Enter a non-negative amount with at most two decimal places.')
        return int(x*100)
    except (InvalidOperation, TypeError): raise Invalid('Invalid amount.')

def rate(v):
    p=money(v)
    if p>10000: raise Invalid('Rate must be between 0 and 100 percent.')
    return p

def pct(p,r): return int((Decimal(p)*Decimal(r)/10000).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
def calculate(base,gst,tds):
    tax=pct(base,gst); withholding=pct(base,tds)
    return dict(base=base,gst=tax,gross=base+tax,expected_tds=withholding,expected_net=base+tax-withholding)

def iso(v):
    try: return date.fromisoformat(str(v)).isoformat()
    except (ValueError,TypeError): raise Invalid('Use a valid date (YYYY-MM-DD).')

def month_date(month,day):
    if not re.fullmatch(r'\d{4}-\d{2}',str(month)): raise Invalid('Select a valid month.')
    try:
        y,m=map(int,month.split('-')); return date(y,m,min(day,monthrange(y,m)[1]))
    except ValueError: raise Invalid('Invalid billing month.')

def clean(v,limit=240,required=True):
    if not isinstance(v,str): raise Invalid('Expected text.')
    v=v.strip()
    if (required and not v) or len(v)>limit or '\x00' in v: raise Invalid('Required field missing or too long.')
    return v

def email(v):
    v=clean(v,254).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v): raise Invalid('Enter a valid email address.')
    return v

def bounds_int(v,lo,hi):
    if isinstance(v,bool): raise Invalid('Expected whole number.')
    try: n=int(v)
    except (ValueError,TypeError): raise Invalid('Expected whole number.')
    if str(n)!=str(v) or not lo<=n<=hi: raise Invalid('Number outside allowed range.')
    return n

def check_evidence(pages,quotes,required):
    if not isinstance(quotes,dict): raise Invalid('Provide source evidence.')
    results={}
    for k in required:
        q=quotes.get(k,{})
        if not isinstance(q,dict): raise Invalid('Invalid evidence.')
        page=bounds_int(q.get('page'),1,len(pages)); quote=clean(q.get('quote',''),1500)
        norm=lambda s:' '.join(s.split()).casefold()
        if len(norm(quote))<8 or norm(quote) not in norm(pages[page-1]): raise Invalid(f'Source quote for {k} not found on selected page.')
        results[k]={'page':page,'quote':quote}
    return results
