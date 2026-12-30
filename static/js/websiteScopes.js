import { api } from './services/liveApi.js';
import { escapeHtml as esc } from './core/sanitize.js';

const presets = [
  ['Amazon','https://www.amazon.in/','Product search and filters'],
  ['Flipkart','https://www.flipkart.com/','Product search and sorting'],
  ['IRCTC Air','https://www.air.irctc.co.in/','Flight search and results']
];
const $ = id => document.getElementById(id);
const val = id => $(id).value.trim();
const button = (id,label) => '<button type="button" class="btn btn-sm btn-ghost" id="'+id+'">'+esc(label)+'</button>';
const field = (id,label,v='',type='text') => '<label>'+esc(label)+'<input autocomplete="off" type="'+type+'" id="'+id+'" value="'+esc(v)+'"></label>';
const choose = (id,label,items,v) => '<label>'+esc(label)+'<select id="'+id+'">'+items.map(([k,name])=>'<option value="'+esc(k)+'" '+(k===v?'selected':'')+'>'+esc(name)+'</option>').join('')+'</select></label>';
const list = (id,label,items,v) => choose(id,label,items.split(' ').map(k=>[k,k]),v);
const grid = html => '<div class="scope-grid">'+html+'</div>';
const date = t => t ? new Date(t*1000-new Date(t*1000).getTimezoneOffset()*60000).toISOString().slice(0,16) : '';

export async function mountScopes(root,refresh,selected) {
  const [data,vault]=await Promise.all([api('website-scopes'),api('credentials')]);
  if(!root.isConnected)return;
  const message = text => { $('scope-notice').textContent=text; };
  function bind(id,fn){
    $(id).onclick=async()=>{
      try { message(''); await fn(); }
      catch(error){message(error.message);}
    };
  }
  root.innerHTML='<p class="muted-note">Register any authorized HTTP (local/loopback) or HTTPS (staging, enterprise, or public) target URL below. Optional example templates grant no access.</p>'+
    grid(presets.map(([name,url,idea],i)=>'<div class="scope-card">'+button('preset'+i,name+' (example)')+'<small>'+esc(idea)+'</small></div>').join(''))+
    grid(field('scope-name','Website name')+field('scope-url','Exact entry URL including path','','url')+button('scope-register','Register inactive website'))+
    '<p class="muted-note">Only use non-sensitive test data. Keep credentials in the encrypted vault.</p>'+
    choose('scope-picker','Registered website',[['','Choose a profile'],...data.profiles.map(r=>[r.policy.website_id,r.name+' / '+(r.active?'Owner approved':'Inactive')])],selected)+
    '<div id="scope-editor"></div><p role="status" id="scope-notice"></p>';
  if (data.draft_only) {
    const banner=document.createElement('p');
    banner.setAttribute('role','note');
    banner.textContent='Draft preview only. You can register and review settings. Vault changes, activation and runs are disabled on this preview.';
    root.prepend(banner);
    for(const id of ['vault-account','secret','credential','vault','add-site'])if($(id))$(id).disabled=true;
  }
  presets.forEach(([name,url],i)=>bind('preset'+i,()=>{ $('scope-name').value=name; $('scope-url').value=url; }));
  async function save(fields){
    const next=await api('website-scopes','POST',fields);
    await refresh(next.policy.website_id);
  }
  bind('scope-register',()=>save({action:'register',name:val('scope-name'),url:val('scope-url')}));
  $('scope-picker').onchange=edit;
  edit();
  function edit(){
    const box=$('scope-editor');
    box.replaceChildren();
    message('');
    const record=data.profiles.find(r=>r.policy.website_id===val('scope-picker'));
    if(!record)return;
    const p=record.policy, local=record.url.startsWith('http:'), login=p.login||{};
    const modes=Object.entries(data.modes).filter(([k])=>k!==(local?'external_read_only':'local'));
    const refs=vault.credentials.filter(c=>c.website_id===p.website_id).map(c=>[c.id,c.name]);
    const submit=(action,extra={})=>save({action,website_id:p.website_id,approval:record.approval,...extra});
    box.innerHTML='<div class="scope-card"><strong>'+esc(record.url)+'</strong><small>Revision '+record.revision+' / '+(record.active?(record.public_grant?'Read-only authorization current':'Signed and current'):'Inactive')+'</small></div>'+
      '<p>1. Ask the site owner for a scope file or enter the approved pages below. 2. Save and export the revision. 3. Import the owner signature, then confirm this website in Agent 01. Execution requires both human approvals in Agents 02 and 03.</p>'+
      '<label>Load owner settings for this URL (JSON, draft only)<input type="file" id="scope-import" accept=".json"></label>'+
      grid(choose('scope-mode','Testing mode',modes,p.mode)+field('scope-ref','Owner reference',p.reference)+field('scope-expiry','Expiry in local time',date(p.expires),'datetime-local')+
        field('scope-limit','Request cap per session, up to '+(local?400:60),p.limit,'number')+
        field('scope-delay','Minimum interval in ms, '+(local?0:500)+' to 5000',p.interval_ms,'number')+
        (local?'':field('scope-ip','Public IPv4 supplied by owner',p.ip))+field('scope-header','Optional POST header name sent as 1',Object.keys(p.headers||{})[0]))+
      '<h4>Approved paths</h4><small>Include exact queries, scripts, styles, images and API calls. Discovery visits GET pages that have a readiness alias.</small>'+
      '<div id="scope-routes"></div>'+button('add-route','Add path')+
      '<h4>Controls and operations</h4><small>Choose short aliases starting with a letter. Use unique CSS selectors from the approved site.</small>'+
      '<div id="scope-controls"></div>'+button('add-control','Add control')+
      '<div id="scope-auth"><h4>Approved account</h4><small>Choose a vault entry for this site. Supply selectors only.</small>'+
      grid(choose('scope-vault','Vault reference',[['','Choose a test account'],...refs],login.credential_ref)+field('login-path','Sign-in POST path',login.path)+field('login-submit','Sign-in alias',login.submit)+
        field('login-user','Username CSS selector',login.fields?.username)+field('login-pass','Password CSS selector',login.fields?.password)+field('login-cookie','Cookie name only',login.cookie)+field('login-success','Success page path',login.success))+'</div>'+
      '<p class="muted-note">Drafts can omit the owner reference, public IPv4 or expiry. Activation requires complete details. Saving revokes the previous authorization. Export a saved revision for independent owner review.</p>'+
      (local?button('scope-autodiscover','Auto-discover local DOM (draft)'):'')+
      button('scope-save','Save scope for review')+button('scope-export','Export saved review')+button('scope-revoke','Revoke authorization')+
      '<details><summary>Owner approval</summary><p>'+(record.local_operator?'Reviewed local loopback target. You can activate directly without signing keys.':record.public_grant?'Exact anonymous GET-only scope approved by this host.':data.trust?'Import the owner signature for this saved revision.':'No trusted owner key installed. Activation is disabled for external HTTPS sites without owner sign-off.')+'</p>'+
      field('scope-signature','Public signature in Base64')+button('scope-activate','Verify and activate saved scope')+'</details>';
    const dirty=()=>{
      $('scope-activate').disabled=true;
      $('scope-export').disabled=true;
      message('Unsaved settings. Save for review before exporting or activating.');
    };
    box.oninput=e=>{if(!['scope-signature','scope-import'].includes(e.target.id))dirty();};
    $('scope-import').onchange=async e=>{
      try {
        const f=e.target.files[0];
        if(!f || f.size>65000)throw Error();
        const loaded=JSON.parse(await f.text());
        if(loaded.url!==record.url || !loaded.policy)throw Error();
        const draft=await api('website-scopes','POST',{action:'preview',website_id:p.website_id,approval:record.approval,policy:loaded.policy});
        const original=record.policy;
        record.policy=draft.policy;
        try {edit();} finally {record.policy=original;}
        dirty();
        message('Settings loaded for review. Check each permission and select your test account if required. Save before export.');
      } catch {message('Choose a valid owner settings file for this exact website.');}
    };
    let serial=0;
    function add(parent,build){
      const row=document.createElement('div'),key='rule'+(++serial)+'-';
      row.className='scope-card';
      row.dataset.key=key;
      row.innerHTML=build(key)+button(key+'remove','Remove');
      $(parent).append(row);
      bind(key+'remove',()=>{row.remove();dirty();});
      return key;
    }
    function route(r={}){
      const key=add('scope-routes',k=>grid(list(k+'method','Method','GET POST',r.method)+list(k+'resource','Resource','document fetch xhr script stylesheet image',r.resource)+
        field(k+'path','Exact path',r.path)+field(k+'ready','Ready alias for discovery',p.views[r.path]))+
        '<div id="'+k+'post">'+grid(list(k+'purpose','Purpose','search login logout submit',r.purpose)+field(k+'trigger','Trigger alias',r.trigger)+list(k+'format','Encoding','json form',r.format))+
        '<label>Exact synthetic bodies, one JSON object per line. Exclude credentials.<textarea id="'+k+'bodies">'+esc((r.bodies||[{}]).map(b=>JSON.stringify(b)).join('\n'))+'</textarea></label></div>');
      const sync=()=>{ $(key+'post').hidden=val(key+'method')!=='POST'; };
      $(key+'method').onchange=sync;sync();
    }
    function control(alias='',css='',ops=[]){
      add('scope-controls',k=>grid(field(k+'alias','Control alias',alias)+field(k+'css','CSS selector',css))+
        '<div class="scope-ops">'+data.operations.map(op=>'<label><input type="checkbox" value="'+esc(op)+'" '+(ops.includes(op)?'checked':'')+'>'+esc(op.replaceAll('_',' '))+'</label>').join('')+'</div>');
    }
    p.routes.forEach(route);
    if(!p.routes.length)route({path:new URL(record.url).pathname});
    Object.entries(p.controls).forEach(([k,[css,ops]])=>control(k,css,ops));
    if(!Object.keys(p.controls).length)control();
    bind('add-route',()=>{route();dirty();});
    bind('add-control',()=>{control();dirty();});
    const sync=()=>{ $('scope-auth').hidden=val('scope-mode')!=='authenticated'; };
    $('scope-mode').onchange=sync;sync();
    if(local && $('scope-autodiscover')){
      bind('scope-autodiscover',async()=>{
        const draft=await api('website-scopes','POST',{action:'autodiscover',website_id:p.website_id,approval:record.approval});
        const original=record.policy;
        record.policy=draft.policy;
        try {edit();} finally {record.policy=original;}
        dirty();
        message('Discovered local DOM routes and controls as a draft. Review, click Save scope for review, then Activate.');
      });
    }
    bind('scope-save',async()=>{
      const next={website_id:p.website_id,mode:val('scope-mode'),reference:val('scope-ref'),expires:Date.parse(val('scope-expiry'))/1000,
        limit:Number(val('scope-limit')),interval_ms:Number(val('scope-delay')),views:{},routes:[],controls:Object.create(null)};
      if (!val('scope-expiry')) next.expires=0;
      if (next.expires && !(next.expires>Date.now()/1000))throw Error('Choose a future expiry.');
      if(!local)next.ip=val('scope-ip');
      if(val('scope-header'))next.headers={[val('scope-header')]:'1'};
      for(const row of $('scope-routes').children){
        const k=row.dataset.key,method=val(k+'method'),resource=val(k+'resource'),path=val(k+'path'),ready=val(k+'ready');
        const rule={method,resource,path};
        if(!path.startsWith('/'))throw Error('Each exact path must start with /.');
        if(ready){
          if(method!=='GET'||resource!=='document')throw Error('Only GET documents can have a readiness alias.');
          next.views[path]=ready;
        }
        if(method==='POST'){
          if(next.mode==='external_read_only')throw Error('Read-only profiles permit GET requests only.');
          Object.assign(rule,{purpose:val(k+'purpose'),trigger:val(k+'trigger'),format:val(k+'format')});
          try {rule.bodies=val(k+'bodies').split('\n').map(line=>JSON.parse(line));}
          catch {throw Error('Enter one JSON object per line for the exact POST bodies.');}
        }
        next.routes.push(rule);
      }
      for(const row of $('scope-controls').children){
        const k=row.dataset.key,alias=val(k+'alias'),css=val(k+'css'),ops=[...row.querySelectorAll(':checked')].map(c=>c.value);
        if(!alias||!css||!ops.length||next.controls[alias])throw Error('Each control needs a unique alias, selector and allowed operation.');
        next.controls[alias]=[css,ops];
      }
      if(next.mode==='authenticated')next.login={credential_ref:val('scope-vault'),path:val('login-path'),submit:val('login-submit'),
        fields:{username:val('login-user'),password:val('login-pass')},cookie:val('login-cookie'),success:val('login-success')};
      if(!record.active||confirm('Saving revokes the current scope. Continue?'))await submit('save',{policy:next});
    });
    bind('scope-export',()=>{
      const a=document.createElement('a');
      a.download='website-scope-r'+record.revision+'.json';
      a.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    });
    if(record.active)message('Approved. In Agent 01 choose this website, review and confirm it. Use Run agent in Execution Studio after both approvals. Cancel stops a running job. Revoke blocks further requests.');
    if(record.public_grant||record.local_operator)$('scope-signature').closest('label').hidden=true;
    $('scope-activate').disabled=(!data.trust&&!record.public_grant&&!record.local_operator)||!record.revision||record.active;
    bind('scope-activate',()=>submit('activate',record.local_operator?{local_operator:true}:record.public_grant?{public_readonly:true}:{signature:val('scope-signature')}));
    $('scope-revoke').disabled=!record.active;
    bind('scope-revoke',()=>{if(confirm('Revoke this saved authorization?'))return submit('revoke');});
  }
}
