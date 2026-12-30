"""Only synthetic Jira records; capture the real attempt-creation boundary without a runner."""
import json
import os
from threading import Event
from unittest.mock import patch

import test_live as live
from backend import db, execution, intelligence as ai, pipeline


def synthetic_row(key='QA-10', version='revision-one'):
    return dict(key=key, fields=dict(project=dict(key='QA'), issuetype=dict(name='Story'), updated=version,
                                     summary='Synthetic quantity', description='Reject zero'))


def seed(case, ident='f', linked=False):
    case.enterContext(patch.dict(os.environ, JIRA_BASE_URL='https://jira.invalid'))
    r = case.r
    if linked:
        r = case.call('inputs', dict(source_mode='jira', issue='QA-10'), method='PATCH')
        with patch.object(ai, 'jira', return_value=synthetic_row()), patch.object(ai, 'ask', return_value=live.STORY):
            scope = case.call('jira/source-preview')
            case.call('jira/authorize', dict(revision=scope['revision'], data_owner_confirmed=True, provider_sharing=True))
            r = db.read(r['run_id'])
            pipeline.perform(r, 1, {}, Event())
    else:
        db.revise(r, 'story', live.STORY)
    db.revise(r, 'documents', dict(cases=live.CASES))
    db.revise(r, 'automation', dict(engine='python', files={'bindings.json':json.dumps(dict(tests=live.BINDINGS))}))
    for k in ('documents', 'automation'):
        r['approvals'][k] = dict(status='approved', revision=r[k]['revision'], hash=r[k]['hash'])
    class Captured(Exception):
        pass
    with patch.object(execution, 'verify'), patch.object(execution, 'write_files'), patch.object(execution, 'save', side_effect=Captured):
        with case.assertRaises(Captured):
            execution.execute(r, {}, Event())
    attempt = r['attempts'][-1]
    attempt['results']['Intentional'] = dict(status='failed',at=1700000000.25,duration=0.125)
    r['defects'] = [dict(id=ident, attempt=attempt['id'], test='Intentional', expected='Wrong',
                         observed=str(attempt['results']['Intentional']), title='Intentional', failure_signature=['Intentional',None,None])]
    db.save(r, 'fixture.detected')
    case.r = r


def matched(r, key):
    d = r['defects'][0]
    item = ai.jira_findings.entry(r, d, current=False)
    return dict(key=key, fields={**item['payload']['fields'], 'issuelinks':[
        dict(type=dict(name='Relates'), outwardIssue=dict(key=item['link']))] if item['link'] else []})
