"""Real offline Java/Cucumber, with no credentials crossing into Maven or Chrome."""
import json
import os
import subprocess
import threading
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from test_owner_scope import site, rule, action
from backend import agentlog, automation as auto, db, execution, intelligence, integrations, selenium_bridge


def test_bridge_rejects_stale_or_unselected_actions():
    state=selenium_bridge.ReviewedSteps({'Case':[action('#sign','vault_login'),action('#state','expect_text','OK')]})
    for value in ('Other 1','Case 2','Case 0'):
        with pytest.raises(ValueError):
            state.boundary(value)
    with pytest.raises(ValueError):
        state.consume('Case 1')
    state.boundary('Case 1')
    with pytest.raises(ValueError):
        state.consume('Case 2')
    with pytest.raises(ValueError):
        state.boundary('Case 2')
    assert state.consume('Case 1')['operation']=='vault_login'
    with pytest.raises(ValueError):
        state.consume('Case 1')
    state.boundary('Case 2')
    with pytest.raises(ValueError):
        state.consume('Case 2')
    with patch.object(subprocess,'Popen') as spawn,pytest.raises(db.Problem):
        list(execution.stream(['mvn','-Dstudio=true'],Path('.'),threading.Event(),1,vault_value='unused'))
    spawn.assert_not_called()
    with patch.object(subprocess,'Popen') as spawn,pytest.raises(db.Problem):
        list(execution.stream(['mvn','test'],Path('.'),threading.Event(),1,vault_value='unused'))
    spawn.assert_not_called()


def test_scoped_action_denies_ambiguous_tab_and_missing_dialog(site):
    from playwright.sync_api import sync_playwright
    from backend.target_scope import SCOPED_CHROMIUM_ARGS, install_guard, scoped_documents
    entry,policy,hits,*_=site
    documents=scoped_documents(entry,policy)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(env=auto.safe_env(),args=SCOPED_CHROMIUM_ARGS)
        context=browser.new_context(service_workers='block')
        relay=install_guard(context,entry,policy)
        page=context.new_page()
        page.goto(entry.replace('/start','/home'))
        with pytest.raises(ValueError,match='Expected one native'):
            selenium_bridge.scoped_action(context,page,documents,relay,action('#modal','click_dismiss'),1500)
        context.new_page()
        with pytest.raises(ValueError,match='one approved'):
            selenium_bridge.scoped_action(context,page,documents,relay,action('#login','vault_login'),1500)
        assert not any(method=='POST' for method,path in hits)
        browser.close()


def test_java_private_login_and_native_confirmation(site):
    if not Path(db.MAVEN).is_file() or not list((db.ROOT/'data/selenium/chromedriver/win64').glob('*/chromedriver.exe')):
        pytest.skip('Matching offline Java prerequisites unavailable')
    entry, policy, hits, bearer, session=site
    web,ref='1'*32,'2'*32
    policy.update(login={'path':'/login','website_id':web,'credential_ref':ref})
    policy['routes'] += [rule('/login','fetch','POST'),rule('/private','fetch')]
    actions=[action('#login','click'),action('#state','expect_text','Ready'),action('#login','vault_login'),action('#state','expect_text','Signed in'),action('#confirm','click_dismiss'),action('#state','expect_text','Dismissed')]
    key=Fernet.generate_key()
    maven,stream,popen=auto.maven,execution.stream,subprocess.Popen
    def offline(*args):
        return maven('-o',*args)
    def child(cmd,*args,**kwargs):
        if '-Dstudio=true' in cmd:
            assert kwargs['stdin']==subprocess.DEVNULL
            assert all(v not in str((cmd,kwargs.get('env',{}))) for v in (bearer,session))
        return popen(cmd,*args,**kwargs)
    def inspected(*args,**kwargs):
        if kwargs.get('vault_value') != bearer:
            pytest.fail('Missing host-side handoff',pytrace=False)
        assert kwargs['bridge_review']['policy'] == policy
        with patch.object(subprocess,'Popen',child):
            for line in stream(*args,**kwargs):
                if isinstance(line,str):
                    assert not line.startswith('STUDIO ') and all(v not in line for v in (bearer,session))
                yield line
    with TemporaryDirectory(dir=db.ROOT) as scratch, ExitStack() as cleanup:
        cleanup.callback(agentlog.close)
        root=Path(scratch)
        with patch.multiple(db,DB=root/'fixture.sqlite',FILES=root/'files',AGENT_LOGS=root/'logs'),patch.object(auto,'FILES',root/'files'),patch.object(execution,'FILES',root/'files'),patch.dict(os.environ,{'AEROTEST_OWNER_SCOPES':json.dumps({entry:policy}),'AEROTEST_TARGETS':entry,'AEROTEST_VAULT_KEY':key.decode()}),patch.object(auto,'maven',offline),patch.object(execution,'maven',offline),patch.object(execution,'stream',inspected),patch.object(integrations,'check_after_run'):
            db.initialize()
            with db.connection() as connection:
                connection.executemany('INSERT INTO profiles VALUES(?,?,?)',[(web,'websites',json.dumps(dict(url=entry))),(ref,'credentials',json.dumps(dict(website_id=web,cipher=Fernet(key).encrypt(bearer.encode()).decode())))])
            inputs=intelligence.Inputs(url=entry,confirmed=True,website_id=web,engine='java',java_bdd=True).model_dump()
            r=db.new_run('Fixture',inputs)
            r['config']={'screenshots':'steps','timeout':6}
            db.revise(r,'story',{'acceptance':['Flow']})
            db.revise(r,'documents',{'cases':[dict(id='Smoke',expected='Dismissed',requirement='Flow',priority='P1',severity='S1',suite='fixture')]})
            dom=auto.inspect(r)
            body=auto.project(r,{'tests':[{'id':'Smoke','actions':actions}]},dom)
            db.revise(r,'automation',body)
            for idx in range(1,4):
                r['agents'][f'agent0{idx}']['status']='completed'
            for kind in ('documents','automation'):
                r['approvals'][kind]={k:r[kind][k] for k in ('hash','revision')}
                r['approvals'][kind]['status']='approved' if kind=='documents' else 'pending'
            with pytest.raises(db.Problem,match='Approve current automation'):
                execution.execute(r,{'scope':'all'},threading.Event())
            assert not r['attempts'] and not any(method=='POST' for method,path in hits)
            r['approvals']['automation']['status']='approved'
            execution.execute(r,{'scope':'all'},threading.Event())
            attempt=r['attempts'][-1]
            assert attempt['status']=='completed' and attempt['results']['Smoke']['status']=='passed'
            assert attempt['frames']==[]
            # TestNG publishes static result icons even when native browser capture is disabled.
            from zipfile import ZipFile
            with ZipFile(next((db.M2/'org/testng/testng').glob('*/*.jar'))) as jar:
                icons={Path(name).name:jar.read(name) for name in jar.namelist() if name.endswith(('.png','.gif'))}
            for f in root.rglob('*'):
                if f.suffix.lower() in ('.png','.jpg','.jpeg','.gif','.webp'):
                    assert f.parent.name=='surefire-reports' and f.name in icons and f.read_bytes()==icons[f.name]
            assert hits.count(('POST','/login'))==hits.count(('GET','/private'))==1
            assert not any(v.encode() in f.read_bytes() for f in root.rglob('*') if f.is_file() for v in (bearer,session))
