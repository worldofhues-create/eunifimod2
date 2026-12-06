// No tabs, history, webRequest, page content or location permissions.
const ALARM='hcf-work-sample';
async function pulse(){
  const {pairing}=await chrome.storage.local.get('pairing');
  if(!pairing?.enabled||!pairing.origin||!pairing.token)return;
  try{
    const state=await chrome.idle.queryState(60);
    const res=await fetch(pairing.origin+'/api/companion/pulse',{method:'POST',credentials:'omit',redirect:'error',headers:{'Content-Type':'application/json','Authorization':'Bearer '+pairing.token},body:JSON.stringify({state})});
    const current=(await chrome.storage.local.get('pairing')).pairing;
    if(!current?.enabled||current.token!==pairing.token)return;
    if(res.status===401){await chrome.storage.local.set({pairing:{origin:pairing.origin,enabled:false},lastStatus:'Pairing revoked or expired'});await chrome.alarms.clear(ALARM);return;}
    await chrome.storage.local.set({lastStatus:res.ok?(await res.json()).status:'Request rejected'});
  }catch{await chrome.storage.local.set({lastStatus:'Offline / no sample recorded'});}
}
chrome.runtime.onMessage.addListener((message,sender,respond)=>{
  if(sender.id!==chrome.runtime.id)return;
  if(message==='start'){chrome.alarms.create(ALARM,{periodInMinutes:5});pulse();respond(true);}
  else if(message==='stop'){chrome.alarms.clear(ALARM);respond(true);}
});
chrome.alarms.onAlarm.addListener(a=>{if(a.name===ALARM)pulse()});
chrome.runtime.onStartup.addListener(async()=>{const {pairing}=await chrome.storage.local.get('pairing');if(pairing?.enabled)chrome.alarms.create(ALARM,{periodInMinutes:5});});
