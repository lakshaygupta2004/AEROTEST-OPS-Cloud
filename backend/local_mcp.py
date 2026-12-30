"""Loopback-only, stateless Streamable HTTP MCP subset for the local OPS clients."""
import hmac,json,os,secrets,threading,re
from flask import Flask,request,jsonify
from waitress import create_server

VERSION='2025-06-18'

def serve(name,port,tools):
    app=Flask(name,static_folder=None)
    app.config['MAX_CONTENT_LENGTH']=4_000_000
    token=secrets.token_urlsafe(48)
    @app.post('/mcp')
    def handle():
        if request.remote_addr!='127.0.0.1' or request.host!=f'127.0.0.1:{port}' or request.headers.get('Origin') is not None:
            return '',403
        if not hmac.compare_digest(request.headers.get('Authorization','').encode(),('Bearer '+token).encode()):
            return '',401
        msg=request.get_json(silent=True)
        if not isinstance(msg,dict) or msg.get('jsonrpc')!='2.0':return '',400
        method=msg.get('method')
        rid=msg.get('id')
        def error(code):return jsonify(jsonrpc='2.0',id=rid,error=dict(code=code,message='Request declined'))
        if method=='notifications/initialized' and rid is None:return '',202
        if type(rid) not in (int,str):return '',400
        params=msg.get('params',{})
        if not isinstance(params,dict):return error(-32602)
        if method=='initialize':
            result=dict(protocolVersion=VERSION,capabilities={'tools':{'listChanged':False}},serverInfo=dict(name=name,version='1.0'))
        elif request.headers.get('MCP-Protocol-Version',VERSION)!=VERSION:return '',400
        elif method=='ping':result={}
        elif method=='tools/list':
            result=dict(tools=[dict(name=k,description=fn.__doc__ or k,inputSchema=schema,annotations=dict(readOnlyHint=ro)) for k,(fn,schema,ro) in tools.items()])
        elif method=='tools/call':
            key=params.get('name')
            if not isinstance(key,str) or key not in tools:return error(-32602)
            fn,schema,ro=tools[key]
            args=params.get('arguments',{})
            if not isinstance(args,dict) or not set(schema['required'])<=set(args)<=set(schema['properties']):return error(-32602)
            try:
                value=fn(**args)
                result=dict(isError=False,structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
            except Exception:
                result=dict(isError=True,content=[dict(type='text',text='Operation unavailable or outside the authorized scope')])
        else:return error(-32601)
        return jsonify(jsonrpc='2.0',id=rid,result=result)
    server=create_server(app,host='127.0.0.1',port=port,threads=4,expose_tracebacks=False)
    threading.Thread(target=server.run,daemon=True,name=name).start()
    return server,token

def schema(*keys):
    return dict(type='object',properties={k:dict(type='string') for k in keys},required=list(keys),additionalProperties=False)

def jira_tools():
    from .intelligence import jira,jira_pages,description
    from .jira_source import project_key,version
    from .db import require,check
    def list_projects():
        """Return only the configured project after confirming read access."""
        key=project_key()
        row=jira('project/'+key)
        require(row.get('key')==key,'Unexpected project')
        return dict(projects=[dict(key=key)])
    def search_stories(project):
        """Discover Story keys only in the configured project."""
        require(project==project_key(),'Wrong project')
        rows=jira_pages('search/jql','issues',jql=f'project={project} AND issuetype=Story',fields='updated')
        keys=[r['key'] for r in rows]
        require(len(keys)<=1000 and all(re.fullmatch(project+r'-[1-9][0-9]{0,17}',k) for k in keys),'Unexpected story')
        return dict(keys=keys)
    def read(issue_key,fields):
        project=project_key()
        require(re.fullmatch(project+r'-[1-9][0-9]{0,17}',issue_key),'Wrong project')
        row=jira('issue/'+issue_key,params=dict(fields=','.join(['updated','project','issuetype',*fields])))
        updated=version(row,dict(key=issue_key,project=project))
        return row['fields'],updated
    def issue_metadata(issue_key):
        """Confirm key, type and revision without reading story text."""
        return dict(key=issue_key,updated=read(issue_key,[])[1],type='Story')
    def get_issue(issue_key):
        """Return the selected Story summary and description locally."""
        fields,updated=read(issue_key,['summary','description'])
        return check(dict(key=issue_key,updated=updated,summary=description(fields['summary']),description=description(fields.get('description'))))
    def section(issue_key,setting):
        field=os.getenv(setting,'')
        require(not field or re.fullmatch('customfield_[0-9]+',field),'Invalid field')
        fields,updated=read(issue_key,[field] if field else ['description'])
        value=fields.get(field) if field else None
        text=description(value) if isinstance(value,(dict,str)) else ''
        source=field if text else None
        if not field:
            heading='acceptance criteria' if setting=='JIRA_AC_FIELD' else 'business rules'
            raw=fields.get('description')
            parts=raw.splitlines() if isinstance(raw,str) else [description(x) for x in (raw or {}).get('content',[])]
            lines=[]
            scanning=False
            for part in parts:
                part=part.strip()
                if re.fullmatch(heading+r'\s*:?',part,re.I):
                    scanning=True
                elif part.lower().startswith(heading+':'):
                    lines.append(part[len(heading)+1:].strip())
                    scanning=True
                elif scanning:
                    if re.match(r'(?i)^(acceptance criteria|business rules|notes|description|preconditions|dependencies|scope|assumptions|requirements)\b',part) or part.endswith(':'):break
                    if part:lines.append(part)
            text='\n'.join(lines)
            if text:source='Labelled description section for human review'
        return check(dict(key=issue_key,updated=updated,available=bool(text),source=source,text=text or None))
    def get_acceptance_criteria(issue_key):
        """Return the configured acceptance field if available."""
        return section(issue_key,'JIRA_AC_FIELD')
    def get_business_rules(issue_key):
        """Return explicit Jira business rules only when mapped."""
        return section(issue_key,'JIRA_RULES_FIELD')
    return {f.__name__:(f,schema(*keys),True) for f,keys in [(list_projects,()),(search_stories,('project',)),(issue_metadata,('issue_key',)),(get_issue,('issue_key',)),(get_acceptance_criteria,('issue_key',)),(get_business_rules,('issue_key',))]}

def start_jira():
    server,token=serve('aerotest-jira',8000,jira_tools())
    os.environ.update(JIRA_MCP_URL='http://127.0.0.1:8000/mcp',JIRA_MCP_STORIES_TOOL='search_stories',JIRA_MCP_TOKEN=token)
    return server
