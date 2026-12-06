"""R17 non-secret readiness preflight. Configuration presence is not qualification.
No external service calls and no automatic production activation.
"""
import importlib.util,json,os,re,shutil
from pathlib import Path
from fastapi import Request
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent

def status(env=None):
    e=os.environ if env is None else env
    def present(*ks):return all(bool(e.get(k,'')) for k in ks)
    def https():
        try:
            u=urlsplit(e.get('PUBLIC_ORIGIN',''));return u.scheme=='https' and bool(u.hostname) and not (u.username or u.password or u.path or u.query or u.fragment)
        except ValueError:return False
    gates=dict(postgresql_driver_detected=importlib.util.find_spec('psycopg') is not None,postgresql_client_detected=bool(shutil.which('psql')),postgresql_connection_configured=e.get('DATABASE_URL','').startswith(('postgresql://','postgres://','postgresql+psycopg://')),explicit_entity_configured=present('HCF_ORG_ID','HCF_ENTITY_ID','HCF_INSTANCE_ID','HCF_DOCUMENT_SERIES'),https_origin_configured=https(),secure_session_configured=bool(re.fullmatch('[a-fA-F0-9]{64}',e.get('SESSION_KEY',''))) and e.get('COOKIE_SECURE','1')=='1',owner_credentials_configured=present('ADMIN_EMAIL','ADMIN_PASSWORD_HASH'),mail_credentials_configured=present('MS_TENANT_ID','MS_CLIENT_ID','MS_CLIENT_SECRET','MAIL_FROM'),signed_exchange_key_configured=present('HCF_EXCHANGE_PRIVATE_KEY_FILE','HCF_EXCHANGE_AUDIENCE'),signed_exchange_receiver_configured=present('HCF_EXCHANGE_TRUST_FILE','HCF_EXCHANGE_RECEIVER_AUDIENCE'),issuer_identity_configured=present('ISSUER_NAME','ISSUER_ADDRESS','ISSUER_EMAIL','ISSUER_PAN'),razorpay_test_credentials_configured=present('RAZORPAY_KEY_ID','RAZORPAY_KEY_SECRET','RAZORPAY_WEBHOOK_SECRET'),external_execution_disabled=all(e.get(k,'0')!='1' for k in ('SCHEDULER_ENABLED','AUTOMATION_ENABLED','AUTO_ISSUE_ENABLED','WORKFORCE_AUTOMATION_ENABLED','STUDIO_AUTOMATION_ENABLED','HUES_AUTOMATION_ENABLED','WORKFLOW_AUTOMATION_ENABLED','ALLOW_AI_CONTRACTS','RAZORPAY_TEST_ENABLED')))
    gate=json.loads((ROOT/'RELEASE_GATE.json').read_text());return dict(release=gate['release'],production_qualified=False,production_mode_blocked=True,configuration_only=True,gates=gates,open_gates=gate['open_gates'])

def install(a):
    @a.app.get('/api/commissioning')
    def preflight(r:Request):
        a.get_actor(r);return status()

if __name__=='__main__':print(json.dumps(status(),indent=2));raise SystemExit(1) # deliberately not a production release clearance
