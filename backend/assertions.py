"""Reviewed assertion contracts and deterministic, attempt-local failure evidence."""
import json
import re
from .db import Problem, check, clean, require

TEXT_OPS = ("expect_text", "frame_expect_text")
MARK = "UI text = "

def literal(expected, *, dataset=False):
    """Structured data rows already specify literal values. Keep legacy short labels."""
    if dataset:
        return expected
    lines = expected.splitlines()
    markers = [line for line in lines if line.strip().lower().startswith("ui text")]
    if markers:
        require(len(markers)==1 and lines[-1].startswith(MARK), 'Use one final UI text = "exact label" line in Gate 1',409)
        try:
            value = json.loads(lines[-1][len(MARK):])
        except ValueError:
            value = None
        require(isinstance(value,str) and value.strip() and value.strip()==value and not re.search(r'[\x00-\x1f]',value),
                'Review a nonempty quoted UI text literal in Gate 1',409)
        from .db import check
        return check(value)
    require(len(lines)==1 and len(expected.split())<=4 and not re.search(
        r'(?i)\b(should|shall|must|accepts|rejects|displays|shows|allows|appears|is displayed|is shown)\b',expected),
        'Business outcome needs a reviewed label. Keep the requirement and append a final UI text = "exact label" line in Gate 1.',409)
    return expected

# Only an unambiguous display clause can provide a generated oracle.
_DISPLAY = re.compile(
    r"""(?ix)\b(?:display(?:s|ed)?|show(?:s|n)?|render(?:s|ed)?|read(?:s)?|say(?:s)?|(?:expected\s+)?ui\s+text)\b"""
    r"""\s*(?:the\s+)?(?:exact\s+)?(?:text|message|label)?\s*(?:is|of|[:=])?\s*"""
    r"""(?:"([^"\r\n]+)"|'([^'\r\n]+)'|“([^”\r\n]+)”|‘([^’\r\n]+)’)"""
)

def display_literals(text):
    return {next(v for v in match.groups() if v is not None) for match in _DISPLAY.finditer(text)}

def explicit_requirement(text):
    values=display_literals(text)
    # A negated, alternative or multiple quoted outcome needs human review.
    if len(values)!=1 or re.search(r"(?i)\b(?:not|never|instead|either|or|unless|except)\b",text):
        return None
    value=next(iter(values))
    if re.search(r"""["\u2018\u2019\u201c\u201d']""",_DISPLAY.sub("",text,count=1)):
        return None
    return value

_SELECTOR = re.compile(r"(?i)#[\w-]+|\.[a-z_][\w-]*|//|[<>\[\]{}]|\b(?:xpath|css|querySelector|document\.)|:(?:nth|has|is)\(")
_VALUE_KINDS = {'exact','contains','value','count','number','range','date_before','date_after','url_contains','url_exact'}

def _draft_checks(case, proposals, source, label):
    """Preserve order and fail closed on partial or unsupported model proposals."""
    checks=[]
    if not proposals:
        return
    def review(field):
        case['assertion_review']=f"Check {index} — review {field}."
    for index,raw in enumerate(proposals,1):
        kind=raw.get('kind')
        target=(raw.get('target') or '').strip()
        if not kind:
            return review('assertion type')
        if (not valid_text(target) or _SELECTOR.search(target) or
                any(quoted not in source for quoted in re.findall(r'["“]([^"”]+)["”]',target)) or
                target.casefold() in {'element','target','page','ui','unknown','n/a','tbd','result'}):
            return review('observable target (describe the control or feedback without a selector)')
        item=dict(kind=kind,target=target)
        if kind in _VALUE_KINDS:
            value=raw.get('value')
            if not valid_text(value):
                return review(f'expected value for {kind}')
            if kind in ('exact','contains'):
                if not label or (value!=label if kind=='exact' else value not in label):
                    return review('expected display text (no confirmed literal)')
            elif not re.search(r'(?<![\w.])'+re.escape(value)+r'(?!\w)',source):
                return review(f'expected value for {kind} against the supplied requirements')
            elif kind in ('number','count','range') and not re.search(
                    r'(?<![\w.])'+re.escape(value)+r'(?!\w)',
                    ' '.join(str(case.get(key,'')) for key in ('requirement','expected','data'))):
                return review(f'expected value for {kind} in this case')
            item['value']=value
        if kind=='range':
            upper=raw.get('upper')
            if not valid_text(upper) or not re.search(r'(?<!\w)'+re.escape(upper)+r'(?!\w)',source):
                return review('upper bound for range')
            item['upper']=upper
        if kind in ('ascending','descending'):
            direction = r'ascending|low to high|increasing' if kind=='ascending' else r'descending|high to low|decreasing'
            if not re.search(r'\b(?:'+direction+r')\b',source,re.I):
                return review('sort direction and numeric field')
        checks.append(item)
    try:
        validate_oracles(dict(case,assertions=checks,expected_ui_text=''))
    except (Problem,ValueError) as exc:
        return review(str(exc)[:180] if isinstance(exc,Problem) else 'type, target and expected value')
    case['assertions']=checks
    case['expected_ui_text']=''

def _observable_state(case):
    """Recover only explicitly described states. Never turn test data into UI copy."""
    outcome=case['expected'].strip().rstrip('.')
    alternatives=re.fullmatch(r'([\w -]{3,60}) or ([\w -]{3,70}) (?:appears|is displayed|is visible)',outcome,re.I)
    if alternatives and not re.search(r'\b(not|never|unless|except|error|failure)\b',outcome,re.I):
        return [dict(kind='visible',target=f'{alternatives[1]} or {alternatives[2]}')]
    if re.search(r"\b(not|never|no|unless|except)\b",outcome,re.I):
        return []
    match=re.fullmatch(r'(?i)(?:the )?selected ([\w -]{2,75}) is retained',outcome)
    if match and re.search(r'\b(select|choose|pick)\b',' '.join(case.get('steps',[])),re.I):
        field=match[1].strip()
        if _SELECTOR.search(field) or re.search(r'\b(and|or|password|secret|token)\b',field,re.I):
            return []
        target=f'Selected {field} field'
        return [dict(kind='visible',target=target),
                dict(kind='capture',target=target,value='selectedValue',source='value'),
                dict(kind='compare',target=target,value='selectedValue',source='value')]
    match=re.fullmatch(r"([\w -]{2,120}?) (?:is|are|should be) (visible|displayed|hidden|enabled|disabled)",outcome,re.I)
    if match and not re.search(r"\bor\b",match[1],re.I):
        state=match[2].lower()
        targets=re.split(r'\s+and\s+',match[1],flags=re.I)
        if len(targets)<=5 and all(len(t.strip())>=3 for t in targets):
            return [dict(kind='visible' if state=='displayed' else state,target=t) for t in targets]
    return []

def generated_design(design, source_text):
    # Each generated draft owns its display fields. Do not mutate caller-owned cases.
    design={**design,"cases":[dict(case) for case in design["cases"]]}
    # Repeated conflicting instructions for the same subject require clarification.
    by_subject={}
    for line in re.split(r"(?:[\r\n;]+|(?<=[.!?])\s+)",source_text):
        match=_DISPLAY.search(line)
        if match:
            subject=re.sub(r"^\s*(?:[-*]|\d+[.)])?\s*","",line[:match.start()]).strip().casefold()
            by_subject.setdefault(subject,set()).add(explicit_requirement(line))
    allowed={next(iter(values)) for values in by_subject.values() if len(values)==1 and None not in values}
    for case in design["cases"]:
        label=explicit_requirement(case["requirement"])
        candidate=case.get("expected_ui_text")
        stated=display_literals(case["expected"])
        if (not label or label not in allowed or (stated and stated!={label}) or candidate not in (None,"",label)
                or not valid_text(label)):
            label=""
        case["expected_ui_text"]=label
        proposals=case.pop('assertions',None)
        # A simple, unambiguous state can be recovered even from a legacy
        # response. Never infer a displayed string from business prose.
        if not label and not explicit_requirement(case['requirement']):
            fallback=_observable_state(case)
            if fallback and any(a['kind']=='capture' for a in fallback):
                case['assertions']=fallback
                validate_oracles(case)
                continue
            if not proposals:
                proposals=fallback
        if proposals:
            if explicit_requirement(case['requirement']) and not label:
                case['assertion_review']='Review the conflicting or unconfirmed Expected UI Text.'
            else:
                _draft_checks(case, proposals, source_text, label)
                if case.get('assertion_review'):
                    case['expected_ui_text']=''
    return design

def valid_text(value):
    return (isinstance(value,str) and bool(value.strip()) and value==value.strip()
            and not re.search(r'[\x00-\x1f\x7f]',value) and clean(value)==value)

def separate_legacy(case, *, dataset=False):
    """Normalize only new saves. Never modify an existing signed revision."""
    if "expected_ui_text" in case:
        return case
    expected=case["expected"]
    try:
        value=literal(expected,dataset=dataset)
    except Problem:
        return dict(case,expected_ui_text="")
    if not dataset and expected.splitlines()[-1].startswith(MARK):
        expected=expected.rsplit(MARK,1)[0].rstrip() or value
    elif not dataset and len(expected.split())!=1:
        value=""
    return dict(case,expected=expected,expected_ui_text=value)


def case_literal(case, *, dataset=False):
    if "expected_ui_text" not in case:
        return literal(case["expected"],dataset=dataset)
    value=case["expected_ui_text"]
    require(valid_text(value),"Enter the exact Expected UI Text",409)
    if dataset:
        require(value==case["expected"],"Change this expectation in Test Data",409)
    else:
        explicit=explicit_requirement(case.get("requirement",""))
        require(not explicit or explicit==value,"Expected UI Text conflicts with the explicit requirement",409)
        if any(line.startswith(MARK) for line in case["expected"].splitlines()):
            require(literal(case["expected"])==value,"Conflicting legacy UI assertion",409)
    return check(value)

class UnresolvedAssertion(Problem):
    ui_assertion=True

def validate_oracles(case,dataset=False):
    from .intelligence import Oracle
    from decimal import Decimal
    key=case['id']
    index=0
    def need(ok,message):
        if not ok:
            where=f" check {index}" if index else ""
            raise UnresolvedAssertion(f"{key}{where}: {message}",409)
    need(not dataset and not case.get('expected_ui_text'),"Use one assertion format and preserve linked dataset expectations")
    slots=set()
    checks=case['assertions']
    for index,raw in enumerate(checks,1):
        a=Oracle.model_validate(raw)
        k,v,h=a.kind,a.value,a.upper
        need(not a.dependency or k=="evidence","Dependencies apply to evidence only")
        need(bool(v)==(k in ('exact','contains','url_exact','url_contains','date_after','date_before','number','range','count','attribute','value','capture','minimum','maximum','compare','within')),f"Check the value for {k}")
        need(bool(h)==(k in ('range','within')),'Check the upper bound')
        need(bool(a.attribute)==(k=='attribute'),'Choose an approved attribute only for attribute checks')
        need(a.source=='text' or k in ('capture','compare','date_after','date_before','number','range','within','minimum','maximum','positive','ascending','descending'),'Unexpected field-value source')
        if k in ('date_after','date_before'):
            need(bool(re.fullmatch(r'(?:\d{4}-\d{2}-\d{2}|today(?:[+-]\d{1,3}d)?)',v)),'Use YYYY-MM-DD or today(+/-Nd)')
        if k in ('number','range'):
            need(all(re.fullmatch(r'-?[0-9]{1,12}(?:[.][0-9]{1,6})?',x) for x in ([v,h] if h else [v])),'Enter decimal numbers')
            need(not h or Decimal(v)<=Decimal(h),'Minimum exceeds maximum')
        if k=='count':need(bool(re.fullmatch(r'0|[1-9][0-9]{0,3}',v)),'Enter a nonnegative count')
        if k in ('capture','minimum','maximum'):
            need(re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,39}',v) and v not in slots and v not in ('constructor','prototype','toString'),'Choose a unique capture name')
            slots.add(v)
        if k in ('compare','within'):need(v in slots and (not h or h in slots),'Capture the referenced value first')
    need(checks[-1]['kind'] not in ('capture','minimum','maximum'),'Finish with a comparison')
    explicit=explicit_requirement(case.get('requirement',''))
    if explicit:need(any(x['kind']=='exact' and x.get('value')==explicit for x in checks),'Preserve the explicit display literal')
    return checks

def reviewed_literals(run,cases):
    resolved={}
    issues=[]
    for case in cases:
        key=case["id"]
        dataset=key in run.get("data_sources",{})
        if case.get('assertion_review'):
            issues.append(f"{key} ({case['assertion_review']})")
            continue
        if case.get("assertions"):
            try:
                resolved[key]=validate_oracles(case,dataset)
            except UnresolvedAssertion as exc:
                issues.append(str(exc))
            continue
        try:
            resolved[key]=case_literal(case,dataset=dataset)
        except Problem:
            if dataset:
                action="review the linked Test Data row"
            elif valid_text(case.get("expected_ui_text")):
                action="Expected UI Text conflicts with the requirement or legacy assertion"
            else:
                action="missing or invalid Expected UI Text"
            issues.append(f"{key} ({action})")
    if issues:
        raise UnresolvedAssertion("Gate 1 needs clarification. "+", ".join(issues)+". Resolve the indicated fields, then save and review the new revision.",409)
    return resolved


def observation(value):
    if not isinstance(value,str):
        return None
    if len(value)>160 or clean(value)!=value or re.search(r'(?i)password|secret|bearer|token|session|authorization|cookie|api.?key|[\w-]{24,}|[\x00-\x08\x0b-\x1f]',value):
        return None
    return value

def attach(event, attempt):
    """Bind the runner sample to immutable actions before writing any log or event."""
    sample = event.pop("sample",None)
    if event.get("status")!="failed":
        return
    key,step=event["test"],event.get("step")
    actions=attempt["bindings"].get(key,[])
    if type(step)!=int or not 1<=step<=len(actions):
        return
    action=actions[step-1]
    cfg=attempt['config']
    item=sample if isinstance(sample,dict) else {}
    count=item.get("count")
    count=count if type(count)==int and count>=0 else None
    op=action['operation']
    text=op in TEXT_OPS
    actual=observation(item.get("observed")) if text and count==1 else None
    frame=next((x['frame'] for x in reversed(attempt['frames']) if x.get('test')==key and x.get('step')==step and x.get('retry')==event.get('retry') and x.get('failure_capture')),None)
    event['diagnostic']=dict(operation=op, step=step, locator=action['selector'],match_count=count,
        expected=action['value'] if text else None, observed=actual,
        timeout_ms=cfg['timeout']*1000,timed_out=item.get('timed_out') if type(item.get('timed_out'))==bool else None,
        screenshot=frame)

def analyze(attempt,key):
    result=attempt['results'][key]
    step=result.get('step')
    def binding(k):
        actions=attempt.get('bindings',{}).get(k,[])
        return actions[step-1] if type(step)==int and 1<=step<=len(actions) else {}
    action=binding(key)
    op=action.get('operation')
    locator=action.get('selector')
    peers=[k for k,v in attempt['results'].items() if action and locator and v.get('status')=='failed'
           and v.get('step')==step and binding(k).get('operation')==op and binding(k).get('selector')==locator]
    diag=result.get('diagnostic') or {}
    case=next((c for c in attempt.get('cases',[]) if c['id']==key),{})
    reason='Insufficient runtime evidence. Review this step before assigning a cause.'
    kind='uncertain'
    count=diag.get('match_count')
    bound=bool(locator and diag.get('locator')==locator and diag.get('operation')==op and diag.get('step')==step)
    if op in TEXT_OPS and case:
        from .db import Problem
        try:
            if case_literal(case, dataset=key in attempt.get("datasets",{}))!=action["value"]:
                kind='assertion'
        except Problem:
            kind='assertion'
    if kind=='assertion':
        reason='Review the Gate 1 UI literal and assertion binding before changing the locator.'
    elif bound and type(count)==int and (count==0 or count>1):
        kind='locator'
        reason='No matching element at failure.' if count==0 else 'Ambiguous selector at failure.'
    elif bound and count==1 and op in TEXT_OPS and diag.get('expected')==action.get('value') and isinstance(diag.get('observed'),str) and diag['observed']!=action['value']:
        kind='mismatch'
        reason='Unique match with different text. Review the UI contract, timing and product behavior. No selector change justified.'
    if len(peers)>1:
        reason+=f' {len(peers)} cases share this operation, step and locator. Check a shared binding or page state.'
    retry=result.get('retry')
    retry=retry if type(retry)==int and retry>=0 else None
    return dict(kind=kind,reason=reason,related_cases=peers if len(peers)>1 else [],step=step,operation=op,locator=locator,
                retries=retry,tries=None if retry is None else retry+1)
