"""Personal Outlook. Tokens and review payloads stay in process memory."""
import base64,html,os,re,time,threading
from email.message import EmailMessage
from email.policy import SMTP
from collections import Counter
import requests
from . import db,integrations,gmail_smtp
from .db import require,Problem
from .local_mcp import serve,schema,VERSION

TITLES={
    'started':'Execution started',
    'completed':'Execution completed',
    'failed':'Execution failed',
    'defect':'Defect detected',
    'approval':'Approval required',
    'repair':'AI Repair completed',
    'daily':'Daily testing summary',
    'mobile':'Mobile verification results',
    'report':'Report delivery',
    'integration_failure':'Integration failure',
}
COLORS=['#0f766e','#00796c','#b83244','#9b4620','#6c49c7','#155ab6','#156073','#2563eb','#0d9488','#be123c']
LOGIN='https://login.microsoftonline.com/consumers/oauth2/v2.0/'
GRAPH='https://graph.microsoft.com/v1.0/me/'
URL='http://127.0.0.1:8001/mcp'
flows,accounts,reviews,tickets={},{},{},{}
lock=threading.RLock()

def purge():
    with lock:
        for mapping in (flows,accounts,reviews,tickets):
            for k,v in list(mapping.items()):
                if v.get('until') is not None and v['until']<=time.time():mapping.pop(k,None)

def login(owner,action,data):
    purge()
    if action=='gmail':
        require(data.get('confirmed') is True,'Confirm Gmail sign-in',403)
        creds=gmail_smtp.verify(data)
        with lock:
            flows.pop(owner,None)
            accounts[owner]=dict(**creds,provider='gmail',identity=db.uid(),drafts=False,until=None)
        return dict(connected=True,provider='gmail',drafts=False)
    if action=='disconnect':
        with lock:
            accounts.pop(owner,None)
            flows.pop(owner,None)
            for key in list(reviews):
                if key[0]==owner:reviews.pop(key,None)
        return dict(connected=False)
    try:
        if action=='connect':
            client=data.get('client','')
            require(isinstance(client,str) and re.fullmatch('[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}',client),'Enter the Microsoft application client ID')
            permissions='https://graph.microsoft.com/Mail.Send'
            if data.get('drafts') is True:permissions+=' https://graph.microsoft.com/Mail.ReadWrite'
            res=requests.post(LOGIN+'devicecode',data=dict(client_id=client,scope=permissions),timeout=12,allow_redirects=False)
            require(res.status_code==200,'Check personal accounts and public client flows in Entra.',409)
            v=res.json()
            interval=max(5,int(v.get('interval',5)))
            flows[owner]=dict(client=client,code=v['device_code'],until=time.time()+int(v['expires_in']),interval=interval,next=time.time()+interval)
            return dict(code=v['user_code'],interval=interval)
        f=flows.get(owner)
        require(f,'Sign-in expired. Start again.',409)
        if time.time()<f['next']:return dict(wait=True,interval=f['interval'])
        f['next']=time.time()+f['interval']
        res=requests.post(LOGIN+'token',data=dict(client_id=f['client'],device_code=f['code'],grant_type='urn:ietf:params:oauth:grant-type:device_code'),timeout=12,allow_redirects=False)
        v=res.json()
        if v.get('error') in ('authorization_pending','slow_down'):
            if v['error']=='slow_down':f['interval']+=5
            return dict(wait=True,interval=f['interval'])
        flows.pop(owner,None)
        require(res.status_code==200 and 'access_token' in v,'Sign-in was not completed.',409)
        scopes={s.split('/')[-1].lower() for s in v['scope'].split()}
        require('mail.send' in scopes,'Delegated Mail.Send missing',403)
        accounts[owner]=dict(provider='outlook',token=v['access_token'],until=time.time()+int(v['expires_in'])-60,drafts='mail.readwrite' in scopes,identity=db.uid())
        return dict(connected=True,drafts=accounts[owner]['drafts'])
    except (KeyError,ValueError,requests.RequestException):
        raise Problem('Microsoft sign-in unavailable. Local EML remains available.',502) from None

def compose(r,data):
    kind=data.get('template')
    recipient=data.get('recipient','')
    subject=data.get('subject','')
    body=data.get('body','')
    require(isinstance(kind,str) and kind in TITLES and all(isinstance(x,str) for x in (recipient,subject,body)),'Choose a template')
    require(len(recipient)<=254 and re.fullmatch(r"[a-zA-Z0-9_+.-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",recipient),'Enter one recipient address')
    require(0<len(subject.strip())<=160 and not re.search(r'[\x00-\x1f]',subject) and len(body)<=4000,'Check the subject and body')
    db.check([subject,body])
    a=r['attempts'][-1] if r['attempts'] else {}
    counts=Counter(t['status'] for t in a.get('results',{}).values())
    ran=counts['passed']+counts['failed']
    rate=f"{counts['passed']/ran:.1%}" if ran else 'N/A'
    duration=f"{max(0,a['ended']-a['started']):.2f} s" if a.get('ended') and a.get('started') else 'N/A'
    stats=[('Total',sum(counts.values())),('Passed',counts['passed']),('Failed',counts['failed']),('Skipped',counts['skipped']),('Pass rate',rate),('Duration',duration)]
    refs='Run '+r['run_id']+' | Attempt '+a.get('id','None')+' | Evidence '+(a.get('evidence_seal') or 'Not sealed')
    label=TITLES[kind]
    accent=COLORS[list(TITLES).index(kind)]
    note='Latest attempt in the selected run. Pass rate excludes skipped tests. Template selection does not verify an event.'
    cells=''.join(f'<td style="padding:10px;background:#eef4f8;color:#153453">{k}<br><b style="font-size:18px">{v}</b></td>' for k,v in stats)
    rich=f"""<div style="background:#ecf1f7;padding:18px;font:15px Arial;color:#183149"><div style="max-width:730px;margin:auto;background:white;border-radius:14px;overflow:hidden">
<div style="padding:24px;background:#102642;color:white;border-bottom:6px solid {accent}"><b style="letter-spacing:3px">AEROTEST OPS</b><h2>{label}</h2>{time.strftime('%d %b %Y')}</div>
<div style="padding:22px"><p style="white-space:pre-wrap">{html.escape(body)}</p><table width="100%"><tr>{cells}</tr></table><p>{note}</p><div style="border-left:4px solid {accent};padding:12px;overflow-wrap:anywhere">{html.escape(refs)}</div></div></div></div>"""
    plain='\n'.join([label,body,' | '.join(f'{k} {v}' for k,v in stats),note,refs])
    if data.get('testOnly') is True:
        require(data.get('attachment','none')=='none','Test messages cannot include attachments')
        plain=body
        rich='<div style="padding:26px;background:#102642;color:white;font:16px Arial"><b>AEROTEST OPS</b><p style="background:white;color:#153453;padding:24px;white-space:pre-wrap;border-left:6px solid #00796c">'+html.escape(body)+'</p></div>'
    choice=data.get('attachment','none')
    require(choice in ('none','validation','extent','extent_offline','allure','bundle','cases_xlsx','execution_log') and (choice=='none' or (choice=='cases_xlsx' and r.get('documents',{}).get('body')) or a),'Choose available evidence')
    attachment,content=integrations._mail_attachment(r,choice) if choice!='none' else (None,None)
    return dict(recipient=recipient,subject=subject,rich=rich,plain=plain,attachment=attachment,content=content,kind=kind)

def eml(m,sender=None):
    msg=EmailMessage(policy=SMTP)
    msg['To']=m['recipient']
    msg['Subject']=m['subject']
    if sender:
        from email.utils import formatdate,make_msgid
        msg['From']=sender
        msg['Date']=formatdate(localtime=True)
        msg['Message-ID']=make_msgid(domain='gmail.com')
    else:msg['X-Unsent']='1'
    msg.set_content(m['plain'])
    msg.add_alternative(m['rich'],subtype='html')
    if m['attachment']:
        kind=m['attachment']['kind']
        maintype,subtype={
            'validation':('application','json'),
            'extent':('application','zip'),
            'extent_offline':('application','zip'),
            'allure':('application','zip'),
            'bundle':('application','zip'),
            'cases_xlsx':('application','vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            'execution_log':('text','plain'),
        }[kind]
        msg.add_attachment(m['content'],maintype=maintype,subtype=subtype,filename=m['attachment']['name'])
    return msg.as_bytes()

def deliver(action,approval):
    purge()
    with lock:job=tickets.pop(approval,None)
    require(job and job['action']==action,'Missing single-use approval',403)
    m=job['mail']
    if action=='export_eml':return dict(eml=base64.b64encode(eml(m)).decode())
    account=accounts.get(job['owner'])
    require(account and job['identity']==account['identity'],'Sign in again',403)
    if account.get('provider')=='gmail':
        require(action=='send_mail','Gmail offers local EML drafts only',403)
        return gmail_smtp.submit(account,m['recipient'],eml(m,sender=account['address']))
    draft=action=='create_draft'
    require(not draft or account['drafts'],'Delegated Mail.ReadWrite required',403)
    message=dict(subject=m['subject'],body=dict(contentType='HTML',content=m['rich']),toRecipients=[dict(emailAddress=dict(address=m['recipient']))])
    if m['attachment']:
        message['attachments']=[{'@odata.type':'#microsoft.graph.fileAttachment','name':m['attachment']['name'],'contentBytes':base64.b64encode(m['content']).decode()}]
    result=requests.post(GRAPH+('messages' if draft else 'sendMail'),headers={'Authorization':'Bearer '+account['token']},
                        json=message if draft else dict(message=message,saveToSentItems=True),timeout=15,allow_redirects=False)
    require(result.status_code==(201 if draft else 202),'Microsoft response unconfirmed',502)
    return dict(status='draft_created' if draft else 'accepted_not_delivery_verified')

def start_mail():
    tools={op:((lambda name:lambda approval:deliver(name,approval))(op),schema('approval'),False) for op in ('create_draft','send_mail','export_eml')}
    def clean_sessions():
        while True:
            time.sleep(30)
            purge()
    threading.Thread(target=clean_sessions,daemon=True,name='mail-session-cleanup').start()
    tools['capabilities']=(lambda:dict(templates=TITLES,delivery='Gmail SMTP STARTTLS or delegated Outlook',providers=['gmail','outlook','eml']),schema(),True)
    server,token=serve('aerotest-outlook',8001,tools)
    os.environ.update(OUTLOOK_MCP_URL=URL,OUTLOOK_MCP_TOKEN=token)
    return server

def call(op,args):
    require(os.getenv('OUTLOOK_MCP_URL')==URL and os.getenv('OUTLOOK_MCP_TOKEN'),'Start local Outlook MCP first',503)
    with requests.Session() as s:
        s.trust_env=False
        s.headers.update({'Authorization':'Bearer '+os.environ['OUTLOOK_MCP_TOKEN'],'Accept':'application/json, text/event-stream'})
        def rpc(method,params,n):
            data=dict(jsonrpc='2.0',method=method,params=params)
            if n:data['id']=n
            res=s.post(URL,json=data,timeout=22,allow_redirects=False)
            if not n:
                require(res.status_code==202,'MCP initialization failed',502)
                return
            row=res.json()
            require(res.status_code==200 and row.get('id')==n and 'result' in row,'MCP request failed',502)
            return row['result']
        try:
            require(rpc('initialize',dict(protocolVersion=VERSION,capabilities={},clientInfo=dict(name='ops',version='1')),1)['protocolVersion']==VERSION,'MCP version mismatch')
            s.headers['MCP-Protocol-Version']=VERSION
            rpc('notifications/initialized',{},None)
            result=rpc('tools/call',dict(name=op,arguments=args),2)
            require(not result.get('isError'),'Unconfirmed operation. Check the mailbox before retrying.',502)
            return result['structuredContent']
        except (requests.RequestException,KeyError,ValueError):
            raise Problem('MCP response unavailable. Reconcile before retrying.',502) from None

def process(owner,r,op,data):
    purge()
    rid=r['run_id']
    key=owner,rid
    acct=accounts.get(owner,{})
    if op=='state':
        with db.connection() as cx:
            history=[dict(at=a,event=e) for a,e in cx.execute("SELECT at,kind FROM events WHERE run=? AND (kind LIKE 'notice.%' OR kind LIKE 'agent.%' OR kind LIKE 'approval.%' OR kind LIKE 'execution.test_result' OR kind LIKE 'report.%') ORDER BY seq DESC LIMIT 40",(rid,))]
        return dict(templates=TITLES,provider=acct.get('provider','eml'),connected=bool(acct),drafts=acct.get('drafts',False),history=history)
    if op in ('connect','poll','disconnect','gmail'):return login(owner,op,data)
    if op=='preview':
        m=compose(r,data)
        item=dict(mail=m,identity=acct.get('identity'),owner=owner,revision=db.digest(r),until=time.time()+600,id=db.uid())
        reviews[key]=item
        return dict(provider=acct.get('provider','eml'),id=item['id'],html=m['rich'],subject=m['subject'],recipient=m['recipient'],attachment=m['attachment'])
    require(op in ('send_mail','export_eml','create_draft') and data.get('approved') is True,'Explicit review required',403)
    with lock:
        item=reviews.get(key)
        require(item and item['id']==data.get('id') and item['revision']==db.digest(r) and item['identity']==acct.get('identity'),'Review the current message first',409)
        m=item['mail']
        if m['attachment']:
            meta,content=integrations._mail_attachment(r,m['attachment']['kind'])
            require(meta==m['attachment'] and content==m['content'] and data.get('attachment')==meta['sha256'],'Review the exact attachment first',409)
        if op!='export_eml':
            require(acct and (op!='create_draft' or acct['drafts']),'Connect the required delegated account first',403)
            idem=db.digest([op,m['recipient'],m['subject'],m['plain'],m['attachment']])
            with db.connection() as cx:
                require(not cx.execute("SELECT 1 FROM events WHERE run=? AND kind='notice.requested' AND at>? AND payload=?",(rid,time.time()-900,db.json.dumps(idem))).fetchone(),'Duplicate request. Check your mailbox first.',409)
                cx.execute('INSERT INTO events(run,at,kind,payload) VALUES(?,?,?,?)',(rid,time.time(),'notice.requested',db.json.dumps(idem)))
        reviews.pop(key)
        ticket=db.uid()
        tickets[ticket]=dict(item,action=op,until=time.time()+30)
    try:
        result=call(op,dict(approval=ticket))
        status=result.get('status','eml_exported')
        with db.connection() as cx:
            cx.execute('INSERT INTO events(run,at,kind,payload) VALUES(?,?,?,?)',(rid,time.time(),'notice.'+status,'{}'))
        return result
    finally:tickets.pop(ticket,None)
