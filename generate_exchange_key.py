"""Offline: create a new Ed25519 key pair in an existing private directory, never overwrite."""
import os,sys
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
if len(sys.argv)!=2:raise SystemExit('Usage: python generate_exchange_key.py /private/key-directory')
root=Path(sys.argv[1]).resolve()
if not root.is_dir() or root.stat().st_mode&0o077:raise SystemExit('Use an existing directory with mode 0700.')
private=root/'statement-private.pem';public=root/'statement-public.pem'
if private.exists() or public.exists():raise SystemExit('Refusing to overwrite an existing signing key.')
key=Ed25519PrivateKey.generate();fd=os.open(private,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'wb') as f:f.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
fd=os.open(public,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
with os.fdopen(fd,'wb') as f:f.write(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
print('Signing key created. Share only statement-public.pem through an approved trusted channel.')
