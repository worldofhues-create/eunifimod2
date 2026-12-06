// Auth-independent server-side verification. Trust and recipient mapping must be supplied
// by the receiving application, never inferred from the untrusted envelope.
import { createPublicKey, createHash, verify } from 'node:crypto';
import { readStatement } from './statement.mjs';
const SCHEMA='eunifi.finance.signed_statement.v1';
const keys=['audience','expires_at','export_id','issued_at','key_id','schema','statement_sha256'];
const canonical=v=>Array.isArray(v)?'['+v.map(canonical).join(',')+']':v!==null&&typeof v==='object'?'{'+Object.keys(v).sort().map(k=>canonical(k)+':'+canonical(v[k])).join(',')+'}':JSON.stringify(v).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
const check=(cond,msg)=>{if(!cond)throw new Error(msg)};
export function readSignedStatement(envelope,{publicKeyPem,organisationId,entityId,instanceId,audience,now=Math.floor(Date.now()/1000)}={}){
 check(envelope&&Object.keys(envelope).sort().join(',')==='header,signature,statement','Invalid envelope');
 const h=envelope.header;check(h&&Object.keys(h).sort().join(',')===keys.join(','),'Invalid envelope header');
 const pub=createPublicKey(publicKeyPem);check(pub.asymmetricKeyType==='ed25519','Ed25519 trust anchor required');
 const fingerprint=createHash('sha256').update(pub.export({type:'spki',format:'der'})).digest('hex');
 check(typeof audience==='string'&&audience.length>0&&h.schema===SCHEMA&&h.audience===audience&&h.key_id===fingerprint,'Audience or trust mismatch');
 check(Number.isSafeInteger(now)&&Number.isSafeInteger(h.issued_at)&&Number.isSafeInteger(h.expires_at)&&h.issued_at<=now+30&&now<h.expires_at&&h.expires_at<=h.issued_at+900,'Invalid or expired envelope');
 check(typeof h.export_id==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(h.export_id),'Invalid export ID');
 check(typeof envelope.signature==='string'&&/^[A-Za-z0-9_-]{86}$/.test(envelope.signature)&&verify(null,Buffer.from(canonical(h),'utf8'),pub,Buffer.from(envelope.signature,'base64url')),'Invalid signature');
 check(typeof instanceId==='string'&&envelope.statement?.content?.instance_id===instanceId&&envelope.statement?.sha256===h.statement_sha256,'Source binding mismatch');
 const d=readStatement(envelope.statement,{organisationId,entityId});
 return {...d,instanceId,exportId:h.export_id,keyId:h.key_id,status:'signature_verified_provisional'};
}
