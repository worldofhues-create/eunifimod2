import getpass, hashlib, secrets
p=getpass.getpass('Admin password (minimum 14 characters): ')
if len(p)<14: raise SystemExit('Too short')
s=secrets.token_bytes(16)
print(s.hex()+':'+hashlib.scrypt(p.encode(),salt=s,n=2**14,r=8,p=1).hex())
