import { api } from './services/liveApi.js';
const el=id=>document.getElementById(id);
const btn=(id,text)=>'<button type="button" class="btn btn-sm btn-ghost" id="'+id+'">'+text+'</button>';
// Only a preference is stored. Mail and notification contents never go into storage.
const alertKey='aerotest.desktopAlerts';
function alertsEnabled(){
 try{return window.Notification?.permission==='granted' && localStorage.getItem(alertKey)==='on';}
 catch{return false;}
}
function alertLabel(){return alertsEnabled()?'Disable desktop alerts':'Enable desktop alerts';}
export function notifyRunEvent(id,event){
 if(!/^(notice[.]|agent[.]|approval[.]|execution[.]test_result$|report[.]|mobile[.]companion_evidence_accepted$)/.test(event.type) || !alertsEnabled())return;
 try{
  new Notification('AEROTEST OPS',{body:event.type.replaceAll('_',' '),tag:'aerotest-'+id+'-'+event.seq});
 }catch{/* Revoked or unavailable notifications must never interrupt Live updates. */}
}
export function mailPanel(){
  return '<section class="card-live panel-reveal" id="personal-panel"><h2>Email &amp; notifications</h2>'+
    '<p id="personal-account" class="muted-note">Local draft mode</p>'+
    '<details id="gmail-login" open><summary>Connect personal Gmail</summary><p>Both inputs are masked. Use a Google app password, never your regular password. Gmail stays signed in until you disconnect, switch accounts, end this browser session or restart the local server.</p>'+
    '<div class="row"><label>Gmail address <input id="gmail-address" type="password" autocomplete="off" spellcheck="false" autocapitalize="none" maxlength="74"></label>'+
    '<label>App password <input id="gmail-app" type="password" autocomplete="new-password" spellcheck="false" autocapitalize="none" maxlength="32"></label>'+
    btn('gmail-verify','Verify Gmail via STARTTLS')+btn('gmail-disconnect','Disconnect mail')+'</div>'+
    '<p id="gmail-status" role="status" tabindex="-1" aria-live="polite" style="padding:12px;border:2px solid currentColor;border-radius:8px;font-weight:600;scroll-margin:90px">smtp.gmail.com · 587 · Certificate verification required. Both fields clear when you verify. No email is sent.</p></details>'+
    '<details><summary>Connect personal Outlook (Optional)</summary><p>Optional integration. No Microsoft Entra registration or Outlook credentials are required when using Gmail. Use a Microsoft public client ID only if you explicitly want Outlook Graph access.</p>'+
    '<div class="row"><input id="ms-client" placeholder="Application (client) ID" autocomplete="off"><label><input type="checkbox" id="ms-draft"> Request Mail.ReadWrite for cloud drafts</label>'+
    btn('ms-connect','Start sign-in')+btn('ms-disconnect','Disconnect')+'</div><div id="ms-pair" hidden>Use this one-time code only at <a href="https://microsoft.com/devicelogin" target="_blank" rel="noopener noreferrer">Microsoft device login</a> <strong id="ms-code"></strong></div></details>'+
    btn('personal-test','Prepare one test email')+btn('personal-android-sync','Prepare Android notification test email')+'<span id="test-type" class="muted-note"></span>'+
    '<div id="mail-fields"><div class="row"><label>Template <select id="personal-template"></select></label>'+
    '<input id="personal-to" type="email" autocomplete="off" placeholder="One recipient address" aria-label="Recipient">'+
    '<select id="personal-attach" aria-label="Evidence"><option value="none">No attachment</option><option value="validation">Verified validation JSON</option><option value="extent_offline">Verified ExtentReports ZIP (Gmail-safe self-contained offline)</option><option value="extent">Verified ExtentReports ZIP (multi-file Spark assets · local/Outlook)</option><option value="allure">Verified Allure report ZIP</option><option value="bundle">Combined execution evidence ZIP</option><option value="cases_xlsx">Test cases spreadsheet (.xlsx)</option><option value="execution_log">Execution log (.log)</option></select></div>'+
    '<input style="width:100%" id="personal-subject" aria-label="Subject" maxlength="160">'+
    '<textarea id="personal-body" rows="4" aria-label="Message" maxlength="4000" style="width:100%;margin-top:10px"></textarea></div>'+
    btn('personal-preview','Preview message')+'<div role="status" id="personal-result"></div>'+
    '<div id="personal-review" hidden><p id="personal-summary" style="overflow-wrap:anywhere"></p>'+
    '<iframe id="personal-html" title="Email preview" sandbox="" style="width:100%;height:390px;border:0"></iframe><div class="row">'+
    btn('export_eml','Download EML draft')+btn('create_draft','Save to Outlook Drafts')+btn('send_mail','Review and send once')+'</div></div>'+
    '<h3>Notification history</h3><div class="row">'+btn('desktop-opt',alertLabel())+btn('personal-refresh','Refresh history')+'</div>'+
    '<p class="muted-note">Desktop alerts follow the selected run across views and reloads while Live is open. Disable them here. Browser and Windows permissions are required. Android checks are separate.</p>'+
    '<ol id="personal-events" style="max-height:220px;overflow:auto"></ol></section>';
}
const messages={
 started:'An AEROTEST OPS test execution has started for this run. Final metrics will follow upon completion.',
 completed:'Please review the latest execution results and the evidence reference below.',
 failed:'Please investigate the failed checks in this attempt and confirm the cause before retesting.',
 defect:'A finding needs triage. Please review the available evidence before deciding whether to file a defect.',
 approval:'Please review the current revision in AEROTEST OPS. Approval is required in the application.',
 repair:'Please review the repair and its execution evidence before accepting the result.',
 daily:'Here is today’s testing update for this run. The metrics below cover its latest attempt.',
 mobile:'Android wireless verification summary. Note that SMTP acceptance is tracked separately from on-device notification arrival.',
 report:'Attached is the verified offline test report generated from the recorded execution attempt.',
 integration_failure:'An integration check reported an error or unavailable dependency. Review Integration Center diagnostics before retrying.'
};
export async function mountMail(run){
 const root=el('personal-panel');
 if(!root)return;
 const post=(op,data={})=>api('personal/'+run.run_id+'/'+op,'POST',data);
 let preview,generation=0,testOnly=false;
 const say=s=>{if(root.isConnected)el('personal-result').textContent=s;};
 const invalidate=()=>{generation++; preview=null;el('personal-review').hidden=true;el('personal-html').srcdoc='';};
 const bind=(id,fn)=>{el(id).onclick=async e=>{
   const b=e.currentTarget;b.disabled=true;
   try {await fn();}catch(err){say(err.message);}
   finally {b.disabled=false;}
 };};
 async function refresh(){
   const data=await post('state');
   if(!root.isConnected)return;
   el('personal-account').textContent=data.connected && data.provider==='gmail'?'Gmail verified over STARTTLS. Each send requires approval.':data.connected?'Signed in to personal Outlook. Each cloud action needs approval.':'Local EML is ready. No mailbox connected.';
   el('send_mail').hidden=!data.connected;
   el('create_draft').hidden=!data.drafts;
   el('personal-events').replaceChildren(...data.history.map(x=>{
     const li=document.createElement('li');
     li.textContent=new Date(x.at*1000).toLocaleString()+' · '+x.event.replaceAll('_',' ');
     return li;
   }));
   return data;
 }
 const data=await refresh();
 if(!data)return;
 const template=el('personal-template');
 template.replaceChildren(...Object.entries(data.templates).map(([v,label])=>new Option(label,v)));
 template.onchange=()=>{
   testOnly=false;el('test-type').textContent='';el('personal-attach').disabled=false;
   invalidate();
   el('personal-subject').value='AEROTEST OPS · '+data.templates[template.value];
   el('personal-body').value=messages[template.value];
 };
 template.onchange();
 el('mail-fields').oninput=invalidate;
 bind('personal-refresh',refresh);
 function prepareTest(){
   invalidate();testOnly=true;
   el('test-type').textContent=' Test only. No run details, metrics or attachments. Select a template to restore reports.';
   el('personal-attach').value='none';el('personal-attach').disabled=true;
   el('personal-subject').value='AEROTEST OPS · Test email';
   el('personal-body').value='Hi, I’m testing the email feature in my AEROTEST OPS project. Could you let me know whether this message arrived? Thanks!';
   if(!el('gmail-verify').disabled)el('personal-to').focus();
 }
 bind('personal-test',prepareTest);
 function prepareAndroidSync(explicitMarker, testId){
   invalidate();testOnly=true;
   const marker=explicitMarker||('AEROTEST-SYNC-'+Math.random().toString(16).slice(2,10).toUpperCase());
   el('test-type').textContent=' Android correlation marker: '+marker+(testId?' ('+testId+')':'')+' — SMTP acceptance is separate from on-device notification arrival.';
   el('personal-attach').value='none';el('personal-attach').disabled=true;
   el('personal-subject').value='AEROTEST OPS · '+marker;
   el('personal-body').value='Synthetic Android notification verification email.\nCorrelation ID: '+marker+(testId?'\nTest ID: '+testId:'')+'\nNo personal data or attachments included.';
   const mobMarker=document.getElementById('mob-ver-marker');
   if(mobMarker)mobMarker.value=marker;
   el('personal-to').focus();
 }
 bind('personal-android-sync',()=>prepareAndroidSync());
 const onCompanionPrepare=(ev)=>{if(root.isConnected&&ev.detail?.marker)prepareAndroidSync(ev.detail.marker,ev.detail.testId);};
 window.addEventListener('aerotest:prepare-android-mail',onCompanionPrepare);
 bind('gmail-verify',async()=>{
   invalidate();
   const address=el('gmail-address').value.trim(),appPassword=el('gmail-app').value;
   el('gmail-address').value='';el('gmail-app').value='';
   const status=el('gmail-status');
   const button=el('gmail-verify');
   const show=(label,message)=>{
     button.textContent=label;
     status.textContent=message;
     status.focus({preventScroll:true});
     status.scrollIntoView({block:'nearest'});
   };
   el('gmail-disconnect').disabled=true;
   show('Verifying…','Connecting to Gmail via STARTTLS. Both fields were cleared for privacy. Please wait.');
   try{
     await post('gmail',{address,appPassword,confirmed:true});
     if(!root.isConnected)return;
     show('Verify again','Gmail verified. Enter one recipient below and preview the test email. Nothing has been sent.');
     try {await refresh();}
     catch {show('Verify again','Gmail sign-in succeeded. Reload to refresh the mailbox status.');return;}
     if(root.isConnected)prepareTest();
   }catch(err){
     if(!root.isConnected)return;
     const reason=/^(Enter a personal Gmail address|Enter the 16-character Google app password|Gmail rejected sign-in|TLS certificate|Gmail SMTP unavailable|Gmail STARTTLS|Gmail authentication unavailable|Gmail could not confirm)/.test(err.message)
       ? err.message : 'Unable to confirm sign-in. Reload the page and check the local connection.';
     show('Retry verification','Verification failed. '+reason+' Re-enter both fields to retry.');
   }finally{
     if(root.isConnected)el('gmail-disconnect').disabled=false;
   }
 });
 bind('gmail-disconnect',async()=>{
   invalidate();await post('disconnect');await refresh();
   el('gmail-status').textContent='Disconnected. Local EML remains available.';
 });
 bind('desktop-opt',async()=>{
   if(!('Notification' in window))throw Error('Desktop notifications unavailable in this browser.');
   if(alertsEnabled())localStorage.removeItem(alertKey);
   else{
     if(await Notification.requestPermission()!=='granted')throw Error('Desktop permission not granted.');
     localStorage.setItem(alertKey,'on');
   }
   el('desktop-opt').textContent=alertLabel();
   say(alertsEnabled()?'Desktop alerts enabled for this browser.':'Desktop alerts disabled.');
 });
 const timer=setInterval(()=>{if(!root.isConnected){clearInterval(timer);window.removeEventListener('aerotest:prepare-android-mail',onCompanionPrepare);}else if(alertsEnabled() || !el("send_mail").hidden)refresh().catch(e=>say(e.message));},15000);
 bind('ms-connect',async()=>{
   invalidate();
   let flow=await post('connect',{client:el('ms-client').value.trim(),drafts:el('ms-draft').checked});
   if(!root.isConnected)return;
   el('ms-code').textContent=flow.code;el('ms-pair').hidden=false;
   try {
     do{
       await new Promise(resolve=>setTimeout(resolve,flow.interval*1000));
       if(!root.isConnected || el('ms-pair').hidden)return;
       flow=await post('poll');
     }while(flow.wait);
     await refresh();
   }finally{if(root.isConnected){el('ms-pair').hidden=true;el('ms-code').textContent='';}}
 });
 bind('ms-disconnect',async()=>{
   invalidate();el('ms-pair').hidden=true;el('ms-code').textContent='';
   await post('disconnect');await refresh();
 });
 bind('personal-preview',async()=>{
   invalidate();const id=generation;
   const row=await post('preview',{testOnly,template:template.value,recipient:el('personal-to').value.trim(),subject:el('personal-subject').value,body:el('personal-body').value,attachment:el('personal-attach').value});
   if(!root.isConnected||id!==generation)return;
   preview=row;
   el('personal-summary').textContent=row.provider.toUpperCase()+' · '+row.recipient+' · '+row.subject+' · '+(row.attachment?row.attachment.name+' / '+row.attachment.size+' bytes / SHA-256 '+row.attachment.sha256:'No attachment');
   el('personal-html').srcdoc=row.html;el('personal-review').hidden=false;
   say('Preview only. No email sent.');
 });
 for(const op of ['export_eml','create_draft','send_mail'])bind(op,async()=>{
   if(!preview)return;
   const row=preview;
   const label={export_eml:'Download an unsent EML file',create_draft:'Create one draft in Outlook',send_mail:'Send this one email now'}[op];
   if(!confirm(label+'?\n'+el('personal-summary').textContent+'\nConfirm you may share this message and any listed evidence.'))return;
   invalidate();
   const result=await post(op,{id:row.id,approved:true,attachment:row.attachment?.sha256});
   if(result.eml){
     const link=document.createElement('a');
     link.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(result.eml),c=>c.charCodeAt(0))],{type:'message/rfc822'}));
     link.download='AEROTEST-'+template.value+'.eml';link.click();
     setTimeout(()=>URL.revokeObjectURL(link.href),1000);
     say('EML draft downloaded. No email sent.');
   }else say(result.status==='draft_created'?'Outlook draft created. No email sent.':result.status==='smtp_accepted_delivery_unverified'?'Gmail accepted the message. Delivery has not been verified.':'Microsoft accepted the send request. Delivery has not been verified.');
   await refresh();
 });
}
