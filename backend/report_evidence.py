"""Local evidence seal. The attempt database is the trusted reference, not a signature."""
import hashlib
import json
import math
import re
from pathlib import Path

from .db import Problem, require


def intervals(a):
    times = {}
    for key, result in a['results'].items():
        require(re.fullmatch(r'[\w-]+', key), 'Invalid report identifier')
        require(all(type(result.get(k)) in (int,float) and math.isfinite(result[k]) and result[k]>=0
                    for k in ('at','duration')), 'Case timing was not recorded', 409)
        stop = round(result['at'] * 1000)
        times[key] = stop - round(result['duration'] * 1000), stop
    mobile = a.get('notification', {})
    if isinstance(mobile.get('passed'), bool) and mobile.get('test'):
        start = round(mobile['at'] * 1000)
        times[mobile['test']] = start, start + mobile['elapsed_ms']
    for cm in a.get('companion_notifications', []):
        if isinstance(cm.get('passed'), bool) and cm.get('test'):
            start = int(cm['start_ms'])
            times[cm['test']] = start, start + max(0, int(cm['elapsed_ms']))
    return times


def checked_path(folder, name):
    part = Path(name)
    require(not part.drive and not part.is_absolute() and '..' not in part.parts
            and part.as_posix() == name and ':' not in name, 'Unsafe evidence path', 409)
    p = folder / part
    require(p.resolve() == p.absolute() and p.is_file(), 'Missing or linked evidence', 409)
    return p


def inventory(a, folder):
    files = {'execution.log', 'extent.html', 'allure/index.html', 'outcomes.tsv', 'outcomes.json'}
    for dirname in ('spark', 'allure-results'):
        directory = folder / dirname
        require(directory.is_dir() and directory.resolve() == directory.absolute(), 'Missing evidence directory', 409)
        for p in directory.rglob('*'):
            require(p.resolve() == p.absolute(), 'Linked evidence member', 409)
            if p.is_file():
                files.add(p.relative_to(folder).as_posix())
    # Pinned Extent 5.1.2 offline distribution; CSS references the alternate font formats too.
    spark={'spark/'+n for n in ('spark-style.css','spark-script.js','jsontree.js','logo.png','font-awesome.min.css',
           'FontAwesome.otf','fontawesome-webfont.woff2','fontawesome-webfont.woff','fontawesome-webfont.eot',
           'fontawesome-webfont.ttf','fontawesome-webfont.svg')}
    require({n for n in files if n.startswith('spark/')} == spark, 'Unexpected or missing Spark asset', 409)
    for frame in a.get('frames', []):
        name = frame['frame']
        require(re.fullmatch(r'[\w.-]+\.(?:png|jpg|jpeg)', name), 'Invalid screenshot name', 409)
        files.add(name)
        if frame.get('diagnostics'):
            files.add(name + '.json')
    return files


def outcome_source(a):
    return {k: a[k] for k in ('id', 'started', 'ended', 'engine', 'results', 'trials', 'notification', 'companion_notifications') if k in a}


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def correlated_lines(r,a):
    prefix=set(a.get('log_context',()))
    return [line for line in r.get('agent_logs',()) if (event:=json.loads(line)).get('run')==r['run_id']
            and (event.get('attempt')==a['id'] or event.get('correlation') in prefix)]


def log_digest(lines):
    return hashlib.sha256(('\n'.join(lines)+'\n').encode('utf8')).hexdigest()


def stage_members(r, a, folder):
    require(not a.get('evidence_manifest') and not a.get('pending_members'), 'Evidence already staged', 409)
    for key in ('Execution log', 'Allure results', 'ExtentReports results', 'Metrics'):
        require(a['validation']['checks'].get(key) == 'match', 'Native report reconciliation failed: ' + key, 409)
    (folder / 'outcomes.json').write_text(json.dumps(outcome_source(a), sort_keys=True), encoding='utf8')
    lines=correlated_lines(r,a)
    expected_context=set(a.get('log_context',()))
    events=[json.loads(line) for line in lines]
    require(expected_context <= {e['correlation'] for e in events}
            and any(e['agent']=='agent05' and e['event']=='started' and e['attempt']==a['id'] for e in events),
            'Missing pre-report log context',409)
    a['log_prefix']={'count':len(lines),'sha256':log_digest(lines)}
    a['pending_members'] = {name: checksum(checked_path(folder, name)) for name in sorted(inventory(a, folder))}


def seal(r, a, folder, lines):
    require(not a.get('evidence_manifest'), 'Evidence already finalized', 409)
    members = dict(a['pending_members'])
    require(set(members) == inventory(a, folder) and all(checksum(checked_path(folder, k)) == v
            for k, v in members.items()), 'Staged evidence changed before triage completed', 409)
    prefix=a['log_prefix']
    require(lines==correlated_lines(r,a) and log_digest(lines[:prefix['count']])==prefix['sha256'],
            'Pre-report log prefix changed',409)
    events = [json.loads(line) for line in lines]
    tail=[(e['agent'],e['event']) for e in events[prefix['count']:] if e.get('attempt')==a['id']]
    require(('agent05','completed') in tail and ('agent06','started') in tail and
            tail.index(('agent05','completed'))<tail.index(('agent06','started')) and
            len({e['correlation'] for e in events})==len(events),'Incomplete report/triage log sequence',409)
    require(events and all(e['run'] == r['run_id'] and e['attempt'] in (None, a['id']) and e['correlation']
                           for e in events) and events[-1]['agent'] == 'agent06' and events[-1]['attempt'] == a['id']
            and events[-1]['event'] in ('completed','failed','cancelled'), 'Missing terminal triage log', 409)
    with (folder/'agents.log').open('x', encoding='utf8') as f:
        f.writelines(line+'\n' for line in lines)
    members['agents.log'] = checksum(folder/'agents.log')
    manifest = dict(schema=1, run=r['run_id'], attempt=a['id'], members=members)
    with (folder/'manifest.json').open('x', encoding='utf8') as f:
        json.dump(manifest, f, sort_keys=True, indent=2)
    a.update(evidence_manifest=manifest, evidence_seal=checksum(folder/'manifest.json'))
    del a['pending_members']


def verified_members(attempt, folder, *, names=None, max_bytes=None):
    """Check the full sealed set, retaining only requested bytes (empty set = verification only)."""
    try:
        m = attempt.get('evidence_manifest')
        require(m and folder.name == m['attempt'] == attempt['id'] and folder.parent.name == m['run'],
                'Attempt has no finalized evidence', 409)
        limit=len(json.dumps(m,sort_keys=True,indent=2).replace('\n','\r\n').encode('utf8'))
        with checked_path(folder, 'manifest.json').open('rb') as stream:
            encoded=stream.read(limit+1)
        require(len(encoded)<=limit, 'Evidence manifest size changed', 409)
        require(hashlib.sha256(encoded).hexdigest() == attempt['evidence_seal'] and json.loads(encoded) == m,
                'Evidence manifest changed', 409)
        members = m['members']
        require(set(members) == inventory(attempt, folder) | {'agents.log'}, 'Evidence member set changed', 409)
        selected = (set(members) | {'manifest.json'}) if names is None else set(names)
        require(selected <= set(members) | {'manifest.json'}, 'Not a finalized member', 409)
        output = {'manifest.json': encoded} if 'manifest.json' in selected else {}
        remaining = max_bytes if max_bytes is not None else 2**63
        remaining -= sum(map(len, output.values()))
        require(remaining >= 0, 'Report attachment exceeds size limit', 413)
        for name, expected in members.items():
            p = checked_path(folder, name)
            if name in selected:
                require(p.stat().st_size <= remaining, 'Report attachment exceeds size limit', 413)
                with p.open('rb') as stream:
                    data = stream.read() if max_bytes is None else stream.read(remaining + 1)
                remaining -= len(data)
                require(remaining >= 0, 'Report attachment exceeds size limit', 413)
                actual = hashlib.sha256(data).hexdigest()
                output[name] = data
            else:
                actual = checksum(p)
            require(actual == expected, 'Finalized evidence changed: ' + name, 409)
        source=json.dumps(outcome_source(attempt),sort_keys=True).encode('utf8')
        require(hashlib.sha256(source).hexdigest() == members['outcomes.json'], 'Recorded outcomes changed', 409)
        return output
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Problem('Missing or invalid finalized evidence', 409) from exc
