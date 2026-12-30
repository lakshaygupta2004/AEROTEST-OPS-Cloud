"""Jira writes are derived from a captured execution, never from editable routing inputs."""
import json
import re
import time

from . import jira_source
from .db import check, connection, digest, require, uid


def provenance(r):
    src = r['inputs']
    locks = {k: {f: r[k].get(f) for f in ('revision', 'hash')} for k in ('story', 'documents', 'automation')}
    approved = all(v['revision'] and v['hash'] == digest([v['revision'], r[k].get('body'), src])
                   for k, v in locks.items()) and all(
        r['approvals'][k].get('status') == 'approved' and all(r['approvals'][k].get(f) == v for f, v in locks[k].items())
        for k in ('documents', 'automation'))
    consent = r.get('jira_consent') or {}
    dest = jira_source.destination()
    if src['source_mode'] == 'jira':
        scope = consent.get('scope') or {}
        approved = approved and dest and all(scope.get(k) == v for k, v in dest.items()) and (
            scope.get('key') == src.get('issue') and scope.get('inputs') == digest(src) and
            r.get('jira_derived') == digest([consent, locks['story']]))
    else:
        approved = approved and src['source_mode'] in ('prompt', 'upload') and not src.get('issue')
    return dict(schema=1, run=r['run_id'], destination=dest, link=src.get('issue'), url=src.get('url'),
                inputs=digest(src), artifacts=locks, source=digest(consent) if src['source_mode']=='jira' else digest([src['source_mode'], src.get('prompt')]),
                approved=bool(approved and src.get('confirmed') and dest))


def notification_binding(attempt, result):
    return digest(['scheduled-android-v1', attempt['id'], attempt.get('jira_provenance'),
                   result['attempt'], result['test'], result['operation'], result['scope'], result['passed']])


def mapping(r, d, current):
    matches = [a for a in r['attempts'] if a['id'] == d.get('attempt')]
    require(len(matches) == 1, 'No unique source attempt', 409)
    a = matches[0]
    p = a.get('jira_provenance') or {}
    require(p.get('schema') == 1 and p.get('approved') is True and p.get('run') == r['run_id'] and
            p.get('destination') and p['destination'] == jira_source.destination() and p.get('url') == a['config'].get('url') and
            p.get('link') == a.get('story_issue') and (p.get('artifacts') or {}).get('automation') == {'revision': a['revision'], 'hash': a['hash']},
            'Missing or unauthorized attempt mapping', 409)
    test = d.get('test')
    android = 'notification_binding' in d or test == 'ANDROID_' + a['id']
    require(not (current or android) or p == provenance(r), 'Run source or approvals changed; retain this finding as history', 409)
    case = [c for c in a['cases'] if c['id'] == test]
    selected_cases = a['config'].get('selected', [])
    result = a['results'].get(test, {})
    if android:
        mobile = a.get('notification') or {}
        scope = mobile.get('scope') or {}
        require(a.get('status') == 'completed' and not case and test not in selected_cases and test not in a['results'] and
                test == 'ANDROID_' + a['id'] == mobile.get('test') and mobile.get('attempt') == a['id'] and
                mobile.get('passed') is False and 'error' not in mobile and mobile.get('operation') in ('present', 'absent', 'unique') and
                isinstance(scope, dict) and set(scope) == {'device', 'app', 'test'} and
                all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in scope.values()) and
                d.get('notification_binding') == mobile.get('binding') == notification_binding(a, mobile),
                'No matching scoped Android assertion failure', 409)
        signature = [test, 0, 'Android']
        expected, observed = mobile['operation'], 'Assertion failed'
        title = 'Android notification assertion'
    else:
        require(test in selected_cases and len(case) == 1, 'Test is not in the captured attempt', 409)
        require(result.get('status') == 'failed', 'Test has no recorded failure', 409)
        signature = [case[0]['id'], result.get('step'), result.get('error')]
        title, expected, observed = case[0]['title'], case[0]['expected'], str(result)
    require((title, expected, observed, signature) == (d.get('title'), d.get('expected'), d.get('observed'), d.get('failure_signature')),
            'Finding does not match captured failure evidence', 409)
    public_result = 'Assertion failed' if android else {k: result[k] for k in ('status','step','error','retry') if k in result}
    return p, [title, expected, signature], public_result


def entry(r, d, current=True):
    p, failure, observed = mapping(r, d, current)
    dest = p['destination']
    fingerprint = digest([dest, p['link'] or p['source'], p['url'], failure])
    evidence = check(dict({k: d[k] for k in ('id', 'attempt', 'test', 'title', 'steps', 'expected', 'category', 'priority', 'severity', 'notes') if k in d}, observed=observed))
    fields = dict(project={'key': dest['project']}, issuetype={'name': 'Bug'}, labels=['aerotest-' + fingerprint],
                  summary=d['title'][:240], description={'type':'doc','version':1,'content':[{'type':'paragraph','content':[
                      {'type':'text','text':json.dumps(evidence, ensure_ascii=False, sort_keys=True)}]}]})
    payload = {'fields': fields}
    if p['link']:
        payload['update'] = {'issuelinks':[{'add':{'type':{'name':'Relates'},'outwardIssue':{'key':p['link']}}}]}
    return dict(id=d['id'], attempt=d['attempt'], destination=dest, link=p['link'], url=p['url'], fingerprint=fingerprint,
                revision=digest([p, {k:v for k,v in d.items() if k not in ('pending','issue')}]), payload=payload)


def selected(r, ids):
    require(isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids) and len(ids) == len(set(ids)), 'Select distinct findings')
    ds = [d for d in r['defects'] if d['id'] in ids]
    require(len(ds) == len(ids) and all(not d.get('issue') and not d.get('pending') and
            d.get('category') != 'False positive' for d in ds), 'Unknown, excluded, pending or submitted finding', 409)
    return ds


def preview(r, data):
    require(set(data) == {'defect_ids'}, 'Preview accepts only defect IDs')
    items = [entry(r, d) for d in selected(r, data.get('defect_ids'))]
    require(len({i['fingerprint'] for i in items}) == len(items), 'Duplicate findings selected', 409)
    revision = uid()
    r['jira_write_preview'] = dict(revision=revision, fingerprint=digest(items))
    return dict(revision=revision, findings=items)


def persist(db, r, event, ident):
    db.execute('UPDATE runs SET state=? WHERE id=?', (json.dumps(r), r['run_id']))
    db.execute('INSERT INTO events(run,at,kind,payload) VALUES(?,?,?,?)', (r['run_id'], time.time(), event, json.dumps({'id':ident})))


def finish(r, d, item, key, event):
    require(isinstance(key, str) and re.fullmatch(item['destination']['project'] + r'-[1-9][0-9]*', key), 'Invalid Jira response; reservation retained', 409)
    with connection() as db:
        require(db.execute('UPDATE submissions SET issue=? WHERE fingerprint=? AND run=? AND issue IS NULL',
                           (key, item['fingerprint'], r['run_id'])).rowcount == 1, 'Reservation conflict', 409)
        d.pop('pending')
        d['issue'] = key
        persist(db, r, event, d['id'])


def submit(r, data, jira):
    require(set(data) <= {'defect_ids', 'revision', 'human_confirmed'}, 'Submit only the reviewed selection and revision')
    require(data.get('human_confirmed') is True, 'Confirm exact Jira preview')
    ds = selected(r, data.get('defect_ids'))
    items = [entry(r, d) for d in ds]
    lock = r.get('jira_write_preview') or {}
    require(lock and lock.get('revision') == data.get('revision') and lock['fingerprint'] == digest(items), 'Review the current Jira preview', 409)
    r.pop('jira_write_preview')
    for d, item in zip(ds, items):
        project = item['destination']['project']
        label = item['payload']['fields']['labels'][0]
        with connection() as db:
            require(db.execute('INSERT OR IGNORE INTO submissions VALUES(?,?,?,NULL)',
                               (item['fingerprint'], r['run_id'], time.time())).rowcount, 'DUPLICATE_SUBMISSION or pending confirmation', 409)
            d['pending'] = dict(label=label, revision=digest(item))
            persist(db, r, 'jira.requested', d['id'])
        rows = jira('search/jql', destination=item['destination'], params={'jql':f'project={project} AND labels="{label}"'})
        require(rows.get('issues') == [] and not rows.get('nextPageToken'), 'DUPLICATE_SUBMISSION or incomplete lookup', 409)
        result = jira('issue', item['payload'], destination=item['destination'])
        finish(r, d, item, result.get('key'), 'jira.created')


def reconcile(r, data, jira):
    require(set(data) == {'id'}, 'Reconciliation accepts only a pending finding ID')
    ds = [d for d in r['defects'] if d['id'] == data.get('id') and d.get('pending') and not d.get('issue')]
    require(len(ds) == 1, 'No unique pending submission', 409)
    d = ds[0]
    item = entry(r, d, current=False)
    label = item['payload']['fields']['labels'][0]
    require(d['pending'] == dict(label=label, revision=digest(item)), 'Unverified reservation; manual review required', 409)
    project = item['destination']['project']
    rows = jira('search/jql', destination=item['destination'], params={'jql':f'project={project} AND labels="{label}"',
                'fields':'project,labels,issuetype,issuelinks,summary,description', 'maxResults':2})
    issues = rows.get('issues') or []
    require(len(issues) == 1 and not rows.get('nextPageToken'), 'No unique match; reservation retained', 409)
    f = issues[0].get('fields') or {}
    expected = item['payload']['fields']
    links = [l.get('outwardIssue', {}).get('key') for l in f.get('issuelinks', []) if l.get('type', {}).get('name') == 'Relates' and 'outwardIssue' in l]
    require(f.get('project', {}).get('key') == project and label in f.get('labels', []) and f.get('issuetype', {}).get('name') == 'Bug' and
            all(f.get(k) == expected[k] for k in ('summary', 'description')) and 'issuelinks' in f and links == ([item['link']] if item['link'] else []),
            'Jira record differs from confirmed preview; reservation retained', 409)
    finish(r, d, item, issues[0].get('key'), 'jira.reconciled')
