"""Version-bound Jira source authorization. Metadata reads never request story text."""
import os
import re

from .db import check, clean, digest, invalidate, require


PROJECT = r'[A-Z][A-Z0-9_]*'
META = ('updated', 'project', 'issuetype')


def destination():
    host = os.getenv('JIRA_BASE_URL', '').rstrip('/')
    project = os.getenv('JIRA_PROJECT', '')
    if re.fullmatch(r'https://[A-Za-z0-9.-]+', host) and re.fullmatch(PROJECT, project):
        return {'host': host, 'project': project}
    return None


def project_key():
    dest = destination()
    require(dest, 'Configure an authorized Jira host and project', 503)
    return dest['project']


def scope_for(r, model):
    dest = destination()
    project = project_key()
    key = r['inputs'].get('issue')
    require(r['inputs']['source_mode'] == 'jira' and isinstance(key, str) and
            re.fullmatch(project + r'-[1-9][0-9]*', key), 'Select a story in the authorized project', 403)
    fields = ['summary', 'description']
    ac = os.getenv('JIRA_AC_FIELD', '')
    if ac:
        require(re.fullmatch(r'customfield_[0-9]+', ac), 'Invalid acceptance criteria field', 503)
        fields.append(ac)
    provider = os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
    require(re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._-]+)*', provider),
            'Configure an HTTPS model endpoint without credentials or parameters', 503)
    return dict(**dest, key=key, fields=fields, model=model, provider=provider,
                provider_scope=digest([os.getenv('OPENAI_ORG_ID'), os.getenv('OPENAI_PROJECT_ID')]),
                run=r['run_id'], inputs=digest(r['inputs']))


def version(row, scope):
    f = row.get('fields') or {}
    require(row.get('key') == scope['key'] and f.get('project', {}).get('key') == scope['project'] and
            f.get('issuetype', {}).get('name') == 'Story' and isinstance(f.get('updated'), str) and f['updated'],
            'Jira did not confirm the scoped story revision', 409)
    return check(f['updated'])


def read_issue(scope, jira, fields):
    return jira('issue/' + scope['key'], destination={k: scope[k] for k in ('host', 'project')},
                params={'fields': ','.join(fields)})


def preview(r, jira, model):
    scope = scope_for(r, model)
    row = read_issue(scope, jira, META)
    scope['version'] = version(row, scope)
    r['jira_source_preview'] = scope
    return dict(scope=scope, revision=digest(scope))


def content(scope, jira, description):
    row = read_issue(scope, jira, [*META, *scope['fields']])
    require(version(row, scope) == scope['version'], 'Story revision changed; authorize again', 409)
    f = row['fields']
    require(isinstance(f.get('summary'), str) and all(k in f for k in scope['fields']), 'Incomplete Jira story', 409)
    return check({k: clean(f[k]) if k == 'summary' else description(f[k]) for k in scope['fields']})


def protect_legacy_history(r):
    if not r.get('jira_model_sources') and (
        (r.get('inputs', {}).get('source_mode') == 'jira' and r.get('original')) or
        any(a.get('story_issue') and not a.get('jira_provenance') for a in r.get('attempts', []))
    ):
        r['jira_model_sources'] = ['unverified historical source']


def revoke(r):
    protect_legacy_history(r)
    for key in ('jira_source_preview', 'jira_consent', 'jira_derived', 'jira_write_preview'):
        r.pop(key, None)
    if r['inputs']['source_mode'] == 'jira':
        r.pop('original', None)
        invalidate(r, 1)


def authorize(r, data, jira, model, description):
    require(set(data) <= {'revision', 'data_owner_confirmed', 'provider_sharing'}, 'Review the exact server-provided source scope')
    require(data.get('data_owner_confirmed') is True and data.get('provider_sharing') is True,
            'Operator attestation of data-owner authority and approval for provider sharing are required', 403)
    previous = r.get('jira_source_preview')
    scope = scope_for(r, model)
    require(previous and previous == {**scope, 'version': previous.get('version')} and
            data.get('revision') == digest(previous), 'Review the current Jira source scope', 409)
    row = read_issue(scope, jira, META)
    require(version(row, scope) == previous['version'], 'Story revision changed; authorize again', 409)
    body = content(previous, jira, description)
    grant = dict(scope=previous, content_hash=digest(body))
    if r.get('jira_consent') != grant:
        revoke(r)
    r['jira_consent'] = grant
    r.pop('jira_source_preview', None)
    return dict(preview=body, content_hash=digest(body))


def transmission(r, agent, data, jira, model, description):
    protect_legacy_history(r)
    jira_mode = r.get('inputs', {}).get('source_mode') == 'jira'
    if agent != 'agent01' and r.get('jira_model_sources'):
        require(jira_mode and r['jira_model_sources'] == [digest(r.get('jira_consent'))],
                'Mixed Jira source history is not authorized for AI. Use a new run.', 403)
    if jira_mode:
        approved = authorized(r, jira, model, description)
        if agent == 'agent01':
            require(approved == data, 'Story differs from authorized content', 409)
        else:
            require(r.get('jira_model_sources') == [digest(r['jira_consent'])],
                    'Process the authorized Jira source in Agent 01 first', 403)
        return r['jira_consent']


def check_recipient(scope, api):
    require(str(api.base_url).rstrip('/') == scope['provider'] and
            digest([api.organization, api.project]) == scope['provider_scope'],
            'Model client differs from the authorized Jira recipient', 403)


def authorized(r, jira, model, description):
    consent = r.get('jira_consent') or {}
    scope = consent.get('scope') or {}
    require(scope and scope == {**scope_for(r, model), 'version': scope.get('version')},
            'Authorize this Jira source and model before import', 403)
    row = read_issue(scope, jira, META)
    require(version(row, scope) == scope['version'], 'Story revision changed; authorize again', 409)
    body = content(scope, jira, description)
    require(digest(body) == consent.get('content_hash'), 'Story content changed; authorize again', 409)
    return body
