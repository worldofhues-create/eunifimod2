from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML
from decimal import Decimal
import base64
ROOT=Path(__file__).parent
ENV=Environment(loader=FileSystemLoader(ROOT/'templates'),autoescape=select_autoescape(['html']))
LOGO='data:image/png;base64,'+base64.b64encode((ROOT/'static/logo.png').read_bytes()).decode()
def money(p):
    p=int(p); neg=p<0; p=abs(p); a,b=divmod(p,100); s=str(a); last=s[-3:]; s=s[:-3]; groups=[]
    while s: groups.insert(0,s[-2:]);s=s[:-2]
    return ('-' if neg else '')+'₹'+','.join(groups+[last])+f'.{b:02d}'
def words(p):
    try:
        from num2words import num2words
        a,b=divmod(int(p),100)
        return 'Rupees '+num2words(a,lang='en_IN').replace('-',' ').title()+(' and '+num2words(b).title()+' Paise' if b else '')+' Only'
    except ImportError: return money(p)+' only'
ENV.filters['money']=money
def render(doc):
    # HTML is escaped by Jinja. No remote or local user-supplied URLs.
    content=ENV.get_template('document.html').render(d=doc,logo=LOGO,words=words(doc['highlight_amount']))
    return HTML(string=content).write_pdf()

def report_pdf(title,subtitle,sections,notice):
    content=ENV.get_template('report.html').render(title=title,subtitle=subtitle,sections=sections,notice=notice,logo=LOGO)
    return HTML(string=content).write_pdf()
