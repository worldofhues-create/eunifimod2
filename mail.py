import os, base64, requests

def configured():return all(os.getenv(k) for k in ['MS_TENANT_ID','MS_CLIENT_ID','MS_CLIENT_SECRET','MAIL_FROM'])
def send(to,subject,body,attachment=None):
    if not configured():raise RuntimeError('Microsoft 365 sender is not configured.')
    tenant=os.environ['MS_TENANT_ID'];client=os.environ['MS_CLIENT_ID'];secret=os.environ['MS_CLIENT_SECRET'];sender=os.environ['MAIL_FROM']
    token=requests.post(f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token',data={'client_id':client,'client_secret':secret,'scope':'https://graph.microsoft.com/.default','grant_type':'client_credentials'},timeout=15);token.raise_for_status()
    msg={'subject':subject,'body':{'contentType':'Text','content':body},'toRecipients':[{'emailAddress':{'address':to}}]}
    if attachment:
        name,data=attachment;msg['attachments']=[{'@odata.type':'#microsoft.graph.fileAttachment','name':name,'contentType':'application/pdf','contentBytes':base64.b64encode(data).decode()}]
    r=requests.post(f'https://graph.microsoft.com/v1.0/users/{sender}/sendMail',headers={'Authorization':'Bearer '+token.json()['access_token']},json={'message':msg,'saveToSentItems':True},timeout=25);r.raise_for_status()
