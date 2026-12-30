import json, threading, os
from http.server import ThreadingHTTPServer as HTTPServer,BaseHTTPRequestHandler
from unittest.mock import patch
import pytest
from backend import db,automation as auto,execution,intelligence,integrations,agentlog

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type','text/html')
        self.end_headers()
        self.wfile.write(b'<div id="a" role="dialog">Alpha</div><input id="b" value="5"><output class="price">2</output><output class="price">5</output><output class="desc">3</output><output class="desc">1</output><span id="h" hidden>hidden</span>')
    def log_message(self,*args):pass

def checks():
    return [
      ('#a','exact','Alpha'),('#a','contains','lph'),('#a','visible',None),('#a','modal',None),
      ('#a','attribute','dialog'),('#b','value','5'),('#b','number','5'),('.price','range','2'),
      ('.price','ascending',None),('.price','count','2'),('.price','positive',None),('.price','nonblank',None),
      ('#a','capture','title'),('#a','compare','title'),('.price','minimum','lo'),('.price','maximum','hi'),
      ('.price','within','lo'),('#b','compare','hi'),('.desc','descending',None),('#h','hidden',None),('#a','evidence',None)]

@pytest.mark.parametrize('engine,bdd',[('python',False),('java',False),('java',True)])
def test_runners(tmp_path,engine,bdd):
    if engine=='java' and not os.path.isfile(db.MAVEN):pytest.skip('Offline Maven required')
    server=HTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_port}/'
    offline=lambda *args:auto.maven('-o',*args)
    try:
        with patch.multiple(db,DB=tmp_path/'data.db',FILES=tmp_path/'files',AGENT_LOGS=tmp_path/'logs'),patch.object(auto,'FILES',tmp_path/'files'),patch.object(execution,'FILES',tmp_path/'files'),patch.dict(os.environ,{'AEROTEST_TARGETS':url}),patch.object(execution,'maven',offline),patch.object(integrations,'check_after_run'):
            db.initialize()
            r=db.new_run('Assertion check',intelligence.Inputs(url=url,confirmed=True,engine=engine,java_bdd=bdd).model_dump())
            r['config']={'screenshots':'steps','timeout':4}
            db.revise(r,'story',{'acceptance':['Flow']})
            specs=[];actions=[]
            for css,k,v in checks():
                a=dict(target='Example',kind=k)
                if v:a['value']=v
                if k=='range':a['upper']='5'
                if k=='within':a['upper']='hi'
                if css=='#b' and k!='value':a['source']='value'
                if k=='attribute':a['attribute']='role'
                specs.append(a)
                actions.append(dict(operation='assert_ui',selector=css,value=str(len(specs))))
            db.revise(r,'documents',{'cases':[dict(id='Smoke',expected='Business goal',assertions=specs,requirement='Flow',priority='P1',severity='S1',suite='Functional')]})
            dom=auto.inspect(r)
            with pytest.raises(db.Problem):auto.project(r,{'tests':[dict(id='Smoke',actions=actions[1:])]},dom)
            body=auto.project(r,{'tests':[dict(id='Smoke',actions=actions)]},dom)
            db.revise(r,'automation',body)
            for key in ('documents','automation'):
                r['approvals'][key]=dict(status='approved',**{k:r[key][k] for k in ('hash','revision')})
            execution.execute(r,{'scope':'all'},threading.Event())
            result=r['attempts'][-1]['results']['Smoke']
            assert result['status']=='passed',str(result)[:200]
    finally:
        agentlog.close()
        server.shutdown()
        server.server_close()
