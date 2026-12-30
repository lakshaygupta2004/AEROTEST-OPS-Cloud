import json
import os
import re
import subprocess
import sys
from typing import Literal
from pathlib import Path

from pydantic import Field
from playwright.sync_api import sync_playwright

from .db import ROOT, FILES, MAVEN, M2, require, check, target
from .intelligence import Schema, Plan
from . import intelligence
from .target_scope import SCOPED_CHROMIUM_ARGS, owner_scope, install_guard, scoped_documents, ScopeError


def approved_scope(r):
    from .web_access import consent
    modern = consent(r, auto_local=True)
    if modern:
        return modern
    url = target(r['inputs']['url'])
    try:
        scope = owner_scope(url, os.environ.get('AEROTEST_OWNER_SCOPES'))
    except ScopeError:
        from .db import Problem
        raise Problem('Invalid site-owner scope', 403) from None
    if scope is not None:
        require(r['inputs'].get('confirmed'), 'Confirm the scoped target first', 403)
        if 'login' in scope:
            require(r['inputs'].get('website_id') == scope['login']['website_id'], 'Credential is bound to another website', 403)
    return scope
from .form_data import bind_row
from .assertions import reviewed_literals

BASE = ROOT/"backend"
JAVA = "src/test/java/ScenarioTest.java"


class Settings(Schema):
    browser: Literal["chromium","firefox","webkit"]="chromium"
    headless: bool=True
    timeout: int=Field(default=5,ge=1,le=60)
    retries: int=Field(default=0,ge=0,le=2)
    screenshots: Literal["steps","failures","off"]="steps"
    preset: Literal["desktop","tablet","mobile"]="desktop"
    priority: list[str] | None=None
    severity: list[str] | None=None
    technique: list[str] | None=None
    suite: list[str] | None=None
    test_ids: list[str] | None=None


def safe_env():
    return {k:v for k,v in os.environ.items() if k.upper() in
            ("SYSTEMROOT","PATH","PATHEXT","TEMP","TMP","TMPDIR","COMSPEC","USERPROFILE","LOCALAPPDATA",
             "APPDATA","HOME","LANG","LC_ALL","XDG_CACHE_HOME","XDG_CONFIG_HOME","XDG_RUNTIME_DIR",
             "JAVA_HOME","M2_HOME","PROGRAMFILES","PROGRAMFILES(X86)","SYSTEMDRIVE",
             "PLAYWRIGHT_BROWSERS_PATH","CHROME_BIN","AEROTEST_CHROME_BINARY",
             "AEROTEST_CHROMEDRIVER_BIN","AEROTEST_RUNTIME_PROFILE")}


def execution_url(r):
    url = r["inputs"]["url"]
    if url.startswith("https://") and r.get("direct_access"):
        approved_scope(r)
        return url
    return target(url)


def inspect(r):
    require(r["inputs"]["confirmed"],"Confirm target website permission in Agent 01 before DOM inspection or execution",403)
    scope = approved_scope(r)
    url = execution_url(r)
    with sync_playwright() as pw:
        if scope and scope.get("mode"):
            from .web_access import discover
            return discover(r,scope,pw,safe_env(),SCOPED_CHROMIUM_ARGS)
        browser = pw.chromium.launch(env=safe_env(), args=SCOPED_CHROMIUM_ARGS if scope else [])
        page = browser.new_page(service_workers="block", java_script_enabled=not bool(scope), accept_downloads=False)
        install_guard(page.context, url, scope, discovery=True)
        documents = scoped_documents(url,scope) if scope else [url]
        dom = []
        groups_allowed=any(c.get("assertions") for c in ((r.get("documents") or {}).get("body") or {}).get("cases",[]))
        for document in documents:
            response = page.goto(document,timeout=15000)
            require(response and response.ok and (page.url in documents),"Target unavailable or redirected",502)
            observed = page.evaluate("""() => [...document.querySelectorAll('[id],[data-testid],button,input,select,textarea,output,a,[role]')]
        .filter(e => !e.matches('input[type=password],input[type=hidden],script,style'))
        .slice(0,200).flatMap(e=>{
        const candidates=[];
        if(/^[A-Za-z_][A-Za-z0-9_-]*$/.test(e.id)) candidates.push('#'+e.id);
        for(const k of ['data-testid','name','aria-label','role']){
          const v=e.getAttribute(k);
          if(v && /^[A-Za-z0-9_ -]{1,72}$/.test(v)) candidates.push('['+k+'="'+v+'"]');
        }
        for(const token of e.classList){
          if(/^[A-Za-z_][A-Za-z0-9_-]{0,71}$/.test(token)) candidates.push('.'+token);
        }
        const unique=candidates.find(s=>document.querySelectorAll(s).length===1);
        const groups=candidates.filter(s=>document.querySelectorAll(s).length>1)
          .map(selector=>({selector,collection:true,role:'collection',type:'collection',enabled:false}));
        if(!unique)return groups;
        return [...groups,{selector:unique,
        role:e.getAttribute('role')||e.localName, label:e.getAttribute('aria-label')||'',
        type:e.type||'', enabled:!e.disabled&&!e.readOnly&&!!e.getClientRects().length,min:e.min||'', text:e.localName==='button'?e.innerText.slice(0,80):''}] }).filter(e=>e.selector)""")
            for element in observed:
                if element.get("collection") and not groups_allowed:
                    continue
                if element not in dom:
                    dom.append(element)
        browser.close()
    return check([e for e in dom if re.fullmatch(r'[#.][A-Za-z_][\w-]*|\[(?:data-testid|name|aria-label|role)="[\w -]+"\]',e["selector"])])


def bind_data(r,plan,generate=False):
    cases={c["id"]:c for c in r["documents"]["body"]["cases"]}
    for test in plan["tests"]:
        if test["id"] not in r.get("data_sources",{}):
            case = cases.get(test["id"])
            raw = case.get("data") if case else None
            if not isinstance(raw, str) or not raw.lstrip().startswith("{"):
                continue
            try:
                values = json.loads(raw)
            except ValueError:
                continue
            for action in test["actions"]:
                selector = action["selector"]
                if action["operation"] != "fill" or not selector.startswith("#"):
                    continue
                key = selector[1:]
                if key in values and type(values[key]) in (str, int, float):
                    approved = str(values[key])
                    if generate:
                        action["value"] = approved
                    require(action["value"] == approved, "Preserve the approved input value for this field")
            continue
        case=cases[test["id"]]
        bind_row(test["actions"],case["data"],case["expected"],r.get("dataset_links",{}).get(test["id"],{}),generate)


class ReviewedBinding(intelligence.Binding):
    only_browsers: list[Literal["chromium", "firefox", "webkit"]] | None = Field(default=None, min_length=1, max_length=3)


class ReviewedPlan(Schema):
    tests: list[ReviewedBinding]


def validate(r, plan, dom):
    tests = ReviewedPlan.model_validate(plan).model_dump()["tests"]
    cases = r["documents"]["body"]["cases"]
    require(sorted(t["id"] for t in tests)==sorted(c["id"] for c in cases),"Bind every approved case once")
    expected = reviewed_literals(r,cases)
    scope_obj = approved_scope(r) if (r.get("inputs") or {}).get("url") else None
    managed = scope_obj if (scope_obj and scope_obj.get("mode")) else None
    for test in tests:
        if managed and 'login' in managed:
            require(test["actions"][0]["operation"]=="vault_login","Begin each authenticated test with reviewed sign-in")
        require(sum(a['operation']=='vault_login' for a in test['actions']) <= 1, 'Review at most one vault login per case')
        contract=expected[test["id"]]
        checks=[a["value"] for a in test["actions"] if a["operation"]=="assert_ui"]
        if isinstance(contract,list):
            require(not any(x.get('dependency') for x in contract),"Resolve external evidence dependency before automation",409)
            require(checks==[str(i+1) for i in range(len(contract))] and test["actions"][-1]["operation"]=="assert_ui",
                    "Bind every reviewed assertion once in order, finishing with the last check")
            require(not any(a["operation"] in ("expect_text","frame_expect_text") for a in test["actions"]),"Use only approved assertions")
            if any(x["kind"]=="evidence" for x in contract):
                require(not managed and not (approved_scope(r) or {}).get("login"),"Evidence capture disabled in private scopes",403)
        else:
            require(not checks and test["actions"][-1]["operation"] in ('expect_text','frame_expect_text'),"A final assertion is required")
            require(test["actions"][-1]["value"]==contract,"Preserve the approved expectation; edit expected results in Gate 1")
        for action in test["actions"]:
            matches = [e for e in dom if e["selector"]==action["selector"]]
            require(len(matches)==1,"Use a unique observed selector")
            op=action["operation"]
            if matches[0].get("collection"):
                require(op=="assert_ui","Collections are read-only")
            if managed:
                controls=managed["controls"]
                alias=action["selector"]
                require(alias in controls and op in controls[alias][1] and op in matches[0].get("operations",[]),"Operation outside the observed website contract",403)
                if op=="vault_login":
                    require(managed.get("login",{}).get("submit")==alias and action["value"]=="-","Use the reviewed sign-in control")
                if op=="press":require(action["value"] in ("Enter","ArrowDown","ArrowUp","Tab","Escape","Space"),"Unsupported key")
                if op=="click_accept":require(any(r.get("trigger")==alias and r.get("purpose")=="submit" for r in managed["routes"]),"Review the exact submission first")
            else:
                require(op not in ("press","select","wait_visible","wait_enabled","click_accept","return_tab"),"Configure a reviewed website mode for this operation",403)
            if action['operation'] == 'vault_login' and not managed:
                scope = approved_scope(r)
                require(scope and 'login' in scope and action['value'] == '-', 'Vault login requires a reviewed site-bound reference')
            if not managed and action['operation'] in ('click_popup','frame_expect_text','click_dismiss'):
                require(approved_scope(r), 'Extended actions need a site-owner scope')
                if action['operation'] == 'frame_expect_text':
                    require(matches[0]['role'] == 'iframe', 'Choose an observed frame')
                if action['operation'] == 'click_dismiss':
                    require(action['value'] == '-', 'Dialog dismissal takes no input')
            if action["operation"] not in ('expect_text','frame_expect_text','assert_ui'):
                require(not re.search(r"(?i)pay|purchas|delete|transfer|order|checkout|password|remove|destroy",
                                      str(matches[0])),"Restricted interaction")
    bind_data(r,plan)
    return check(plan)


BDD_STEPS = "src/test/java/aerotest/bdd/ReviewedSteps.java"
BDD_FEATURES = "src/test/resources/features"
BDD_PHRASES = {"fill":"When I fill reviewed field", "click":"When I click reviewed control",
               "expect_text":"Then reviewed text matches assertion", "click_popup":"When I open reviewed popup",
               "frame_expect_text":"Then reviewed frame matches assertion", "vault_login":"When I use reviewed synthetic login", "click_dismiss":"When I dismiss reviewed dialog"}


WEB_PHRASES={op:"When I perform reviewed "+op.replace("_"," ") for op in ("press","select","click_accept","return_tab","wait_visible","wait_enabled")}
BDD_PHRASES.update(WEB_PHRASES)
BDD_PHRASES["assert_ui"]="Then reviewed condition holds"

def oracle_js():
    return (BASE/"oracle.js").read_text(encoding="utf-8-sig").strip()

def python_checks(contracts):
    return ("ORACLE_JS="+repr(oracle_js())+"\nCONTRACTS="+repr(contracts)+"\n"+
            (BASE/"oracle_runner.txt").read_text(encoding="utf-8-sig")+"\n")

def java_source(plan,url,datasets=(),*,bdd=False,scope=None,contracts=None):
    managed=scope and scope.get('mode')
    if managed:
        from .web_policy import documents
        allowed=documents(url,scope)
    else:allowed=scoped_documents(url,scope) if scope else ()
    methods_set = {t["id"].replace("-","_") for t in plan["tests"]}
    require(len(methods_set)==len(plan["tests"]),"Ambiguous Java test names")
    literal = lambda s: json.dumps(s, ensure_ascii=False)
    methods = []
    for t in plan["tests"]:
        name=t["id"].replace("-","_")
        annotation="@Test"
        params=""
        if t["id"] in datasets:
            values=[a["value"] for a in t["actions"] if a["operation"]=="fill"]
            names=["input"+str(i) for i in range(len(values))]
            arguments=iter(names)
            pair=",".join(literal(v) for v in [*values,t["actions"][-1]["value"]])
            methods.append('    @org.testng.annotations.DataProvider public Object[][] rows_'+name+
                           '(){return new Object[][]{{'+pair+'}};}')
            annotation='@Test(dataProvider="rows_'+name+'")'
            params=",".join("String "+p for p in [*names,"expected"])
        lines = []
        for i,a in enumerate(t["actions"],1):
            if managed:a=dict(a,selector=scope['controls'][a['selector']][0])
            el = 'element('+literal(a["selector"])+')'
            op = a["operation"]
            v = literal(a["value"])
            if params and op=="fill":
                v=next(arguments)
            elif params and i==len(t["actions"]):
                v="expected"
            line = el+'.click();' if op=="click" else el+'.clear(); '+el+'.sendKeys('+v+');' if op=="fill" else 'assertText('+literal(a['selector'])+','+v+');'
            if op=='assert_ui':
                spec=contracts[t["id"]][int(a["value"])-1]
                slot=literal(spec["value"]) if spec["kind"] in ("capture","minimum","maximum") else "null"
                line='reviewed('+literal(a["selector"])+','+literal(json.dumps(spec))+','+slot+','+str(spec["kind"]=="evidence").lower()+');'
            elif op=='select':
                line='new org.openqa.selenium.support.ui.WebDriverWait(driver,Duration.ofSeconds(Long.getLong("seconds",5L))).until(d -> { List<WebElement> choices=new org.openqa.selenium.support.ui.Select('+el+').getOptions().stream().filter(opt -> '+v+'.equals(opt.getDomProperty("value"))).toList(); if(choices.size()!=1 || !choices.get(0).isEnabled()) return false; choices.get(0).click(); return true; });'
            elif op=='press':
                key={'ArrowDown':'ARROW_DOWN','ArrowUp':'ARROW_UP'}.get(a['value'],a['value'].upper())
                line=el+'.sendKeys(org.openqa.selenium.Keys.'+key+');'
            elif op in ('wait_visible','wait_enabled','return_tab'):
                condition='elementToBeClickable' if op=='wait_enabled' else 'visibilityOfElementLocated'
                line='new org.openqa.selenium.support.ui.WebDriverWait(driver, Duration.ofSeconds(Long.getLong("seconds",5L))).until(org.openqa.selenium.support.ui.ExpectedConditions.'+condition+'(By.cssSelector('+literal(a['selector'])+')));'
                if op=='return_tab':line='driver.close(); driver.switchTo().window(parents.pop()); '+line
            elif op in ('vault_login','click_dismiss','click_accept'):
                line = 'handshake(".scoped-action",current+" "+step);'
            elif op == 'click_popup':
                line = ('parents.push(driver.getWindowHandle()); ' if managed else '')+'openPopup(' + literal(a['selector']) + ');'
            elif op == 'frame_expect_text':
                line = 'assertFrame(' + literal(a['selector']) + ',' + v + ');'
            lines.append(f'        step={i}; handshake(".boundary",current+" "+step); resetSample('+literal(a["selector"])+'); capture(false); '+line)
        if bdd:
            operations = ",".join(literal(a["operation"]) for a in t["actions"])
            actions = ",\n".join("() -> {" + line + "}" for line in lines)
            feature = literal(f"{BDD_FEATURES}/{t['id']}.feature")
            lines = [f"        aerotest.bdd.ReviewedSteps.execute({feature}, new String[]{{{operations}}}, new Runnable[]{{{actions}}});"]
        methods.append('    '+annotation+' public void case_'+name+'('+params+') throws Exception {\n        run('+
                       literal(t["id"])+', () -> {\n'+'\n'.join(lines)+'\n        });\n    }')
    skips = [literal(t['id']) for t in plan['tests'] if t.get('only_browsers') and 'chromium' not in t['only_browsers']]
    template=(BASE/"Scenario.java.txt").read_text()
    if contracts:
        js="return ("+oracle_js()+")([arguments[0],JSON.parse(arguments[1]),arguments[2]])"
        helper=(BASE/"oracle_java.txt").read_text(encoding="utf-8-sig").replace("ORACLE_SCRIPT",literal(js))
        template=template.replace("    int step;",helper+"    int step;").replace("current=id;","current=id; savedValues.clear();").replace("void capture(boolean failed) {","void capture(boolean failed) { lastCapture=null;").replace("driver.getScreenshotAs(OutputType.BYTES));","driver.getScreenshotAs(OutputType.BYTES)); lastCapture=name;")
    if managed:template=template.replace("ChromeDriver driver;","ChromeDriver driver; java.util.Deque<String> parents=new java.util.ArrayDeque<>();")
    return (template.replace("REVIEWED_SKIPS", "Set.of(" + ",".join(skips) + ")")
            .replace('REVIEWED_CAPTURE_MODE', '"off"' if managed or scope and 'login' in scope else 'System.getProperty("shots","steps")')
            .replace('OWNER_DOCUMENTS', 'Set.of('+','.join(map(literal,allowed))+')')
            .replace("PRIVATE_SCOPE","true" if managed or scope and "login" in scope else "false")
            .replace("TARGET_URL",literal(url)).replace("TEST_METHODS","\n".join(methods)))


def project(r, plan, dom):
    validate(r,plan,dom)
    url = execution_url(r)
    contracts={c["id"]:c["assertions"] for c in r["documents"]["body"]["cases"] if c.get("assertions")}
    engine = r["inputs"]["engine"]
    scope = approved_scope(r)
    files = {"bindings.json":json.dumps(plan,indent=2)}
    if scope is not None:
        files['owner-scope.json'] = json.dumps(scope, sort_keys=True, indent=2)
    if engine=="python":
        script = (BASE/'target_scope.py').read_text(encoding='utf8')+'\n'+(BASE/"observer.py").read_text(encoding="utf8")+"\n"+(BASE/"test_template.txt").read_text()
        if scope and scope.get('mode'):
            script="\n".join((BASE/n).read_text(encoding="utf8") for n in ("target_scope.py","web_policy.py","web_runner.txt"))
        if contracts:
            script=python_checks(contracts)+script
            if scope and scope.get("mode"):
                script=script.replace("    page=context.new_page()", """    saved={}
    relay.assert_reviewed=lambda page,css,action,timeout,allowed:assert_reviewed(page,css,CONTRACTS[key][int(action['value'])-1],saved,timeout,allowed)
    page=context.new_page()""")
            else:
                script=script.replace("        self.page = page","        self.saved={}\n        self.page = page").replace("                target.perform(action)", """                if action['operation']=='assert_ui':
                    spec=CONTRACTS[ident][int(action['value'])-1]
                    if spec['kind']=='evidence':
                        if private or config['screenshots']!='steps':raise AssertionError('Enable per-step evidence')
                        shot=target.capture(ident,step)
                        if not shot or not Path(shot).read_bytes().startswith(bytes.fromhex('89504e470d0a1a0a')):raise AssertionError('Missing screenshot')
                        emit(test=ident,step=step,evidence_verified=True)
                    else:
                        assert_reviewed(target.page,action['selector'],spec,target.saved,config['timeout']*1000,documents or [config['url']])
                else: target.perform(action)""").replace("def emit(**event):","        return name\n\ndef emit(**event):")
        compile(script,"test_run.py","exec")
        files.update({"test_run.py":script,"requirements.txt":(ROOT/"requirements.txt").read_text(),
            "README.md":"Use Python 3.12 with requirements.txt and Playwright Chromium. Run python -m pytest -s test_run.py only after approval."})
    else:
        bdd = r['inputs'].get('java_bdd', False)
        if bdd:
            files[BDD_STEPS] = (BASE/'ReviewedSteps.java.txt').read_text()
            if contracts:
                files[BDD_STEPS]=files[BDD_STEPS].rsplit('}',1)[0]+'    @Then("reviewed condition holds {int}") public void condition(int n) { apply("assert_ui", n); }\n}\n'
            if scope and scope.get("mode"):
                extra=[f'    @When("{phrase[5:]} {{int}}") public void step_{op}(int n) {{ apply("{op}", n); }}' for op,phrase in WEB_PHRASES.items()]
                files[BDD_STEPS]=files[BDD_STEPS].rsplit('}',1)[0]+'\n'.join(extra)+'\n}\n'
            for test in plan['tests']:
                ident = test['id']
                steps = [f"    {BDD_PHRASES[a['operation']]} {i}" for i,a in enumerate(test['actions'], 1)]
                files[f'{BDD_FEATURES}/{ident}.feature'] = f'Feature: Approved {ident}\n  Scenario: {ident}\n'+'\n'.join(steps)+'\n'
        files.update({JAVA:java_source(plan,url,r.get("data_sources",{}),bdd=bdd,scope=scope,contracts=contracts),"pom.xml":(BASE/"pom.xml").read_text(),
                      "README.md":"JDK 17+, Maven, Chrome and matching ChromeDriver required. Execute through the approved Studio runner; standalone navigation is disabled."})
    return dict(engine=engine,url=url,dom=dom,files=files)


def _plan_correction_hint(exc, plan, design, dom, literals):
    """Build a secret-free structural correction summary for one bounded Agent 03 retry."""
    hints = []
    if getattr(exc, "schema_errors", None):
        hints.append("Schema issues: " + "; ".join(exc.schema_errors[:5]))
    elif str(exc):
        hints.append("Contract violation: " + str(exc))
    if isinstance(plan, dict) and isinstance(plan.get("tests"), list):
        dom_map = {e["selector"]: e for e in dom}
        req_ids = [c["id"] for c in design["cases"]]
        got_ids = [t.get("id") for t in plan["tests"] if isinstance(t, dict)]
        missing = [cid for cid in req_ids if cid not in got_ids]
        if missing:
            hints.append("Missing test IDs: " + ", ".join(missing))
        for t in plan["tests"]:
            if not isinstance(t, dict) or t.get("id") not in literals:
                continue
            tid = t["id"]
            contract = literals[tid]
            acts = t.get("actions") or []
            if not acts:
                hints.append(f"{tid}: actions must not be empty")
                continue
            if isinstance(contract, list):
                expected_idxs = [str(i + 1) for i in range(len(contract))]
                got_idxs = [a.get("value") for a in acts if a.get("operation") == "assert_ui"]
                if got_idxs != expected_idxs or acts[-1].get("operation") != "assert_ui":
                    hints.append(
                        f"{tid}: emitted assert_ui values {got_idxs} (last op={acts[-1].get('operation')}); "
                        f"MUST emit assert_ui with exact 1-based index strings {expected_idxs} in order, "
                        f"ending with assert_ui '{expected_idxs[-1]}', and NEVER use expect_text or assertion kind/name as value"
                    )
            for idx, a in enumerate(acts, 1):
                sel = a.get("selector")
                op = a.get("operation")
                node = dom_map.get(sel)
                if not node:
                    hints.append(f"{tid} step {idx}: selector '{sel}' is not in observed dom")
                elif "operations" in node and op not in node["operations"]:
                    hints.append(f"{tid} step {idx}: selector '{sel}' supports {node['operations']}, not '{op}'")
                if op == "assert_ui" and not str(a.get("value", "")).strip():
                    hints.append(f"{tid} step {idx}: assert_ui value must be the 1-based assertion index string ('1', '2', ...)")
                if op == "press" and a.get("value") not in ("Enter", "ArrowDown", "ArrowUp", "Tab", "Escape", "Space"):
                    hints.append(f"{tid} step {idx}: press value must be one of Enter, ArrowDown, ArrowUp, Tab, Escape, Space")
    return " | ".join(hints[:8]) or "Ensure every test ID is bound once with valid observed selectors, allowed operations, and non-empty values."


def _bind_literals(plan, literals):
    for test in plan["tests"]:
        last = test["actions"][-1]
        if test["id"] in literals and isinstance(literals[test["id"]], str) and last["operation"] in ("expect_text", "frame_expect_text"):
            last["value"] = literals[test["id"]]


def generate(r):
    design = r["documents"]["body"]
    literals = reviewed_literals(r,design["cases"])
    for case in design["cases"]:
        require(not any(x.get("dependency") for x in case.get("assertions") or []),
                case["id"]+": external evidence dependency is unresolved",409)
    dom = inspect(r)
    has_structured = any(c.get("assertions") for c in design["cases"])
    assert_rule = (
        "For EVERY case listed in required_assertions_per_case, you MUST emit one assert_ui action for EACH entry with value strictly equal to entry.index ('1', '2', '3', ...) in exact ascending order, and the LAST action of the test MUST be the final assert_ui. Do NOT substitute wait_visible, wait_enabled, or expect_text for a required assert_ui check. NEVER put the assertion kind, target, or capture name in assert_ui value; ONLY '1', '2', ... up to len(assertions). For cases without an assertions list NEVER use assert_ui; end with expect_text or frame_expect_text using only the corresponding reviewed_literals value. "
        "For retained selections capture the chosen field immediately after selection and compare it after the stated interaction or focus change. Do not compare two immediate reads. "
        "For alternative outcomes bind only an observed target unique to the allowed states. If a case has no safe binding in dom, omit that case rather than returning empty actions. "
        if has_structured else
        "NEVER use assert_ui (none of these cases have structured assertions). End EVERY test with expect_text (or frame_expect_text for an iframe) using only the corresponding reviewed_literals value, never narrative prose, including expected rejection. "
    )
    if not has_structured:
        dom = [dict(e, operations=[op for op in e.get("operations", []) if op != "assert_ui"]) if "operations" in e else e for e in dom]
    is_scoped = approved_scope(r) is not None
    scope_rule = (
        "Only when scoped, use click_popup to follow an expected new tab, frame_expect_text for a frame's entire body and click_dismiss with value '-' for native dialogs. "
        "When operations are listed on each dom element, use ONLY an operation listed in that specific element's operations array. Use value '-' for click, click_popup, click_dismiss, wait_visible, wait_enabled, return_tab, and vault_login. Use select with an observed option value, press with Enter/ArrowDown/ArrowUp/Tab/Escape/Space, wait_visible or wait_enabled before dynamic actions, click_accept only with the exact authorized confirmation text, and return_tab on a control in the parent tab. Use ordinary click/expect_text for DOM modals. For an approved synthetic login, use vault_login on the sign-in button with value '-'; never request credentials. "
        if is_scoped else
        "This target is unscoped: use ONLY fill, click (with value '-'), and expect_text"
        + (" or assert_ui for reviewed structured checks" if has_structured else "")
        + " (never select, press, wait_visible, wait_enabled, click_accept, return_tab, click_popup, frame_expect_text, click_dismiss, or vault_login). "
    )
    prompt_task = (
        "Return one independent test per case ID in required_ids, copying each ID exactly. Never return empty actions. Never merge dataset rows "
        "or repeated examples, even when all actions are identical. Use only observed selectors from dom and "
        "synthetic data. Copy literal inputs exactly; use an empty string for an empty fill, never a placeholder. "
        "Follow the steps in order. Use fill for inputs, click with value '-' for "
        "buttons. " + assert_rule + "Never guess a control. " + scope_rule + "Omit unimplementable cases rather than returning empty actions."
    )
    req_assertions = {
        c["id"]: [{"index": str(i), "kind": a["kind"], "target": a["target"]} for i, a in enumerate(c["assertions"], 1)]
        for c in design["cases"] if c.get("assertions")
    }
    payload = dict(
        reviewed_literals=literals, scoped=is_scoped, engine=r['inputs']['engine'],
        required_ids=[case["id"] for case in design["cases"]], design=design, dom=dom,
    )
    if req_assertions:
        payload["required_assertions_per_case"] = req_assertions
    recoverable = {
        "Provider returned invalid structured output. Usage was recorded; review the schema and retry deliberately.",
        "Bind every approved case once",
        "Bind every reviewed assertion once in order, finishing with the last check",
        "Use only approved assertions",
        "A final assertion is required",
        "Use a unique observed selector",
        "Operation outside the observed website contract",
        "Collections are read-only",
        "Unsupported key",
    }
    plan = None
    last_exc = None
    for attempt in range(3):
        try:
            if attempt == 0:
                plan = intelligence.ask(r, "agent03", prompt_task, payload, Plan)
            else:
                hint = _plan_correction_hint(last_exc, plan, design, dom, literals)
                retry_payload = dict(payload, previous_validation_feedback=hint)
                plan = intelligence.ask(
                    r, "agent03",
                    prompt_task + " Correct EVERY violation listed in previous_validation_feedback strictly.",
                    retry_payload, Plan,
                )
            _bind_literals(plan, literals)
            bind_data(r, plan, generate=True)
            return project(r, plan, dom)
        except Exception as exc:
            last_exc = exc
            can_retry = (
                attempt < 2
                and bool(os.getenv("OPENAI_API_KEY"))
                and callable(intelligence.ask)
                and getattr(intelligence.ask, "__module__", "").startswith("backend.")
                and (
                    getattr(exc, "schema_errors", None)
                    or (getattr(exc, "args", None) and str(exc.args[0]) in recoverable)
                )
            )
            if not can_retry:
                raise
            try:
                left = intelligence.token_budget(r)
            except Exception:
                left = 0
            if left < 1500:
                raise


def config(r, selected=None):
    settings = Settings.model_validate(r["config"]).model_dump()
    width,height = {"desktop":(1280,720),"tablet":(820,1024),"mobile":(390,844)}[settings["preset"]]
    settings.update(url=execution_url(r),viewport=dict(width=width,height=height),
                    selected=selected if selected is not None else [c["id"] for c in r["documents"]["body"]["cases"]])
    if (approved_scope(r) or {}).get('reference') == 'DIRECT-READ-ONLY':
        settings['timeout'] = max(settings['timeout'], 45)
    if approved_scope(r) is not None:
        settings['scoped'] = True
        require(settings['browser'] == 'chromium', 'Guarded browser sessions require Chromium')
    from . import cloud
    if cloud.is_cloud() or (sys.platform != "win32" and not os.getenv("DISPLAY")):
        settings["headless"] = True
    return settings


def write_files(files, folder):
    folder.mkdir(parents=True,exist_ok=True)
    for name,source in files.items():
        path = folder/name
        require(path.resolve().is_relative_to(folder.resolve()),"Project path outside workspace",403)
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(source,encoding="utf8")


def maven(*args):
    return [MAVEN,"-B","-ntp",f"-Dmaven.repo.local={M2}",*args]


def verify(r):
    body = r["automation"]["body"]
    files = body["files"]
    require(project(r,json.loads(files["bindings.json"]),body["dom"])==body,"Regenerate modified project",409)
    if body["engine"]=="java":
        folder = FILES/r["run_id"]/"validate"
        write_files(files,folder)
        result = subprocess.run(maven("test-compile"),cwd=folder,env=safe_env(),capture_output=True,timeout=120)
        require(not result.returncode,"Maven compilation failed",422)
