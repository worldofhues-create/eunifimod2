"""Offline only. Stop all workers and take a verified backup before legacy adoption."""
import argparse,os,json
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--apply',action='store_true',required=True)
p.add_argument('--adopt-legacy',action='store_true',help='Bind original Hue Cycle primary books and revoke old sessions; no data relabelling.')
a=p.parse_args()
os.environ['HCF_INSTANCE_OFFLINE_ACTION']='adopt-legacy' if a.adopt_legacy else 'provision'
import store
print(json.dumps({'status':'bound','instance':store.INSTANCE.public()},indent=2))
