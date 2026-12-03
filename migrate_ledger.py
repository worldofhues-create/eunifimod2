"""Explicit offline migration; use a backed-up database with old workers stopped."""
import argparse,os
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true',required=True);p.parse_args()
os.environ['HCF_LEDGER_OFFLINE_MIGRATION']='1'
import store
print(f'Migrated {store.MIGRATED_JOURNALS} journal(s). Legacy source preserved; repeat runs are idempotent.')
