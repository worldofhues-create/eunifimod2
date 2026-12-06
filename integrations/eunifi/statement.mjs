// Server-side EUNIFI adapter: no credentials, fetch, mutations, or session sharing.
// Input must come from an independently authorised export process.
import { createHash } from 'node:crypto';
const FIELDS=['opening','debits','credits','closing'];
const FLOW=['opening','operating','investing','financing','closing','unmapped'];
const canonical=v=>{
 if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';
 if(v!==null&&typeof v==='object')return '{'+Object.keys(v).sort().map(k=>canonical(k)+':'+canonical(v[k])).join(',')+'}';
 return JSON.stringify(v).replace(/[\u007f-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0'));
};
export const checksum=content=>createHash('sha256').update(canonical(content),'utf8').digest('hex');
const require=(cond,msg)=>{if(!cond)throw new Error(msg)};
const sum=(a,f)=>a.reduce((n,x)=>n+BigInt(f(x)),0n);
const safe=n=>{require(typeof n==='number'&&Number.isSafeInteger(n),'Unsafe integer monetary amount');return n};
export function readStatement(bundle,{organisationId,entityId}={}){
 require(bundle&&typeof bundle==='object'&&bundle.content&&typeof bundle.content==='object','Missing statement bundle');
 const d=bundle.content;
 require(d.schema==='eunifi.finance.statement.v1'&&d.currency==='INR','Unsupported schema or currency');
 require(typeof organisationId==='string'&&typeof entityId==='string'&&d.organisation_id===organisationId&&d.entity_id===entityId,'Expected authorised entity does not match');
 require(typeof d.period==='string'&&/^\d{4}-(0[1-9]|1[0-2])$/.test(d.period),'Invalid period');
 const [y,m]=d.period.split('-').map(Number);require(d.as_of===new Date(Date.UTC(y,m,0)).toISOString().slice(0,10),'Invalid cutoff');
 require(Array.isArray(d.trial_balance)&&d.trial_balance.length>0&&d.trial_balance.length<=200,'Invalid chart rows');
 const seen=new Set();for(const r of d.trial_balance){
  require(typeof r.account==='string'&&/^\d{4}$/.test(r.account)&&!seen.has(r.account),'Duplicate or invalid account');seen.add(r.account);
  require(['asset','liability','equity','income','expense'].includes(r.type),'Invalid account type');FIELDS.forEach(k=>safe(r[k]));
  require(r.debits>=0&&r.credits>=0&&BigInt(r.opening)+BigInt(r.debits)-BigInt(r.credits)===BigInt(r.closing),'Invalid account bridge');
 }
 require(sum(d.trial_balance,r=>r.opening)===0n&&sum(d.trial_balance,r=>r.closing)===0n&&sum(d.trial_balance,r=>r.debits)===sum(d.trial_balance,r=>r.credits),'Unbalanced statement');
 require(d.cash_flow&&FLOW.every(k=>Number.isSafeInteger(d.cash_flow[k])),'Invalid cash flow');
 const cf=d.cash_flow;require(BigInt(cf.opening)+BigInt(cf.operating)+BigInt(cf.investing)+BigInt(cf.financing)===BigInt(cf.closing),'Cash movement does not bridge');
 const cashRows=d.trial_balance.filter(r=>['1100','1110','1141','1142','1143','1144'].includes(r.account));
 require(sum(cashRows,r=>r.opening)===BigInt(cf.opening)&&sum(cashRows,r=>r.closing)===BigInt(cf.closing)&&sum(d.trial_balance.filter(r=>r.account==='1120'),r=>r.closing)===BigInt(cf.unmapped),'Cash does not match trial balance');
 require(typeof d.source_sha==='string'&&/^[a-f0-9]{64}$/.test(d.source_sha)&&checksum(d)===bundle.sha256,'Checksum mismatch');
 // Return only whitelisted fields. Decimal strings are safe for subsequent Prisma Decimal/BigInt mapping.
 return {schema:d.schema,organisationId:d.organisation_id,entityId:d.entity_id,period:d.period,currency:d.currency,sourceSha:d.source_sha,checksum:bundle.sha256,trialBalance:d.trial_balance.map(r=>({account:r.account,type:r.type,...Object.fromEntries(FIELDS.map(k=>[k,String(r[k])]))})),cashFlow:Object.fromEntries(FLOW.map(k=>[k,String(cf[k])])),status:'provisional_unverified_origin'};
}
