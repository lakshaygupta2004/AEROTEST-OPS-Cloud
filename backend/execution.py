import base64
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from . import cloud
from .automation import config, verify, write_files, safe_env, maven
from .db import FILES, ROOT, ALLURE, Problem, clean, find_chromedrivers, require, save, uid
from .intelligence import ask, Classification
from .assertions import attach, analyze


def select(r, scope):
    cases = r["documents"]["body"]["cases"]
    kind = scope.get("scope","filtered")
    require(kind in ("all","failed","skipped","unfinished","selected","filtered"),"Invalid scope")
    require("test_ids" not in scope or kind=="selected", "Use selected scope for explicit IDs")
    require(set(scope) <= {"scope", "test_ids", "attempt"}, "Unexpected selection fields")
    if kind=="filtered":
        opts = r["config"]
        ids = [c["id"] for c in cases if all(opts.get(k) is None or c[k] in opts[k]
               for k in ("priority","severity","suite","technique")) and
               (opts.get("test_ids") is None or c["id"] in opts["test_ids"])]
    elif kind=="all":
        ids = [c["id"] for c in cases]
    elif kind=="selected":
        ids = scope.get("test_ids",[])
    else:
        previous = r["attempts"][-1] if r["attempts"] else {}
        require(previous.get("hash") and previous["hash"]==r["automation"]["hash"] and
                previous.get("status") in (None, 'completed', 'cancelled', 'blocked', 'interrupted') and
                ("attempt" not in scope or (scope["attempt"] and scope["attempt"] == previous.get("id"))),"No matching prior attempt",409)
        results = previous["results"]
        prior_ids = previous.get("config", {}).get("selected")
        if prior_ids is not None:
            require(isinstance(prior_ids,list) and all(isinstance(key,str) for key in prior_ids)
                    and set(results) <= set(prior_ids), "Inconsistent prior selection",409)
        if kind == "unfinished":
            require(previous.get("status") in ("blocked", "cancelled", "interrupted"), "No unfinished attempt",409)
            require(prior_ids is not None, "Missing prior selection",409)
            ids = [key for key in prior_ids if results.get(key, {}).get("status", "not_run") in
                   ("blocked", "cancelled", "interrupted", "not_run")]
        else:
            ids = [key for key,result in results.items() if result["status"]==kind and result.get('final') is not False]
    require(isinstance(ids,list) and ids and all(isinstance(key,str) for key in ids) and len(set(ids))==len(ids) and
            set(ids)<={c["id"] for c in cases},"No matching tests or invalid selection")
    return ids


def kill_tree(process):
    if process.poll() is None:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, timeout=10)
        else:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            except Exception:
                try:
                    process.terminate()
                except Exception:
                    pass
        if process.poll() is None:
            try:
                process.wait(timeout=3)
            except Exception:
                process.kill()
        process.wait(timeout=10)


def stream(cmd, folder, stop, timeout, *, vault_value=None, bridge_review=None, permit_file=None):
    java = '-Dstudio=true' in cmd
    require(bridge_review is None or java, 'Invalid Studio review', 403)
    require(not java or vault_value is None or bridge_review and 'login' in bridge_review['policy'], 'Missing private Studio review', 403)
    pipe = vault_value is not None and not java
    require(not pipe or (cmd[0] == sys.executable and cmd[1:4] == ['-I','-m','pytest'] and cmd[-1] == 'test_run.py'), 'Invalid private pipe recipient',403)
    env=safe_env()
    if permit_file is not None:env['AEROTEST_SESSION_PERMIT']=str(permit_file)
    popen_kwargs = dict(cwd=folder, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, stdin=subprocess.PIPE if pipe else subprocess.DEVNULL,
                        text=True, errors="replace")
    if sys.platform != "win32":
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **popen_kwargs)
    if pipe:
        try:
            with proc.stdin:
                proc.stdin.write(vault_value+'\n')
        except OSError:
            kill_tree(proc)
            raise Problem('Vault handoff failed', 502) from None
        vault_value = None
    lines = queue.Queue()
    done=threading.Event()
    bridge=None
    if "-Dstudio=true" in cmd:
        from .selenium_bridge import observe
        def watch():
            try:
                url = bridge_review['url'] if bridge_review else json.loads((folder/'config.json').read_text())['url']
                observe(folder,url,stop,done,lines,bridge_review,vault_value)
            except Exception as exc:
                lines.put(Problem("Studio connection failed: "+type(exc).__name__,502))
        bridge=threading.Thread(target=watch,daemon=True)
        bridge.start()
    def pump():
        with proc.stdout:
            for line in proc.stdout:
                lines.put(line.rstrip())
        lines.put(None)
    threading.Thread(target=pump,daemon=True).start()
    end = time.monotonic()+timeout
    try:
        while True:
            require(not stop.is_set(),"Cancelled",409)
            require(time.monotonic()<end,"Runner timed out",408)
            try:
                line = lines.get(timeout=.2)
            except queue.Empty:
                continue
            if line is None:
                break
            if isinstance(line,Problem):
                raise line
            yield line
        yield proc.wait(timeout=5)
    finally:
        done.set()
        kill_tree(proc)
        if bridge:
            bridge.join(10)


def execute(r, scope, stop):
    ids = select(r,scope)
    cfg = config(r,ids)
    if cfg.get('scoped'):
        from .db import eligible
        eligible(r,4)
    if r["inputs"].get("scope_digest") or r.get("direct_access"):
        require(cfg["retries"]==0,"Managed websites require zero retries",409)
    verify(r)
    if r.get('direct_access') and r['inputs']['url'].startswith('https://') and not r['inputs'].get('scope_digest'):
        from .direct_access import revalidate
        revalidate(r['inputs']['url'], r['direct_access']['policy'])
    body = r["automation"]["body"]
    attempt = dict(id=uid(),cases=r["documents"]["body"]["cases"],hash=r["automation"]["hash"],revision=r["automation"]["revision"],
                   config=cfg,started=time.time(),status="running",results={},frames=[],activity=[],logs=[])
    from . import agentlog, automation, jira_findings
    attempt['log_context'] = agentlog.context_ids(r)
    attempt.update(jira_provenance=jira_findings.provenance(r), engine=body["engine"],story_issue=r["inputs"].get("issue"),
        script=dict(path="test_run.py" if body["engine"]=="python" else automation.JAVA,hash=attempt["hash"]),
        bindings={t["id"]:t["actions"] for t in json.loads(body["files"]["bindings.json"])["tests"] if t["id"] in ids},
        datasets={k:v for k,v in r.get("dataset_links",{}).items() if k in ids})
    folder = FILES/r["run_id"]/attempt["id"]
    if body["engine"]=="python":
        cmd = [sys.executable,"-I","-m","pytest","-q","-s","--tb=no","--disable-warnings",
               "--alluredir=allure-results","test_run.py"]
    else:
        require(cfg["browser"]=="chromium","Java supports Chrome only")
        names = "+".join("case_"+i.replace("-","_") for i in ids)
        drivers = find_chromedrivers()
        require(drivers,"Install matching ChromeDriver for Java Selenium execution",503)
        cmd = maven("-Dstudio=true","-Dwebdriver.chrome.driver="+str(drivers[-1]),"-Dtest=ScenarioTest#"+names,"-Dheadless="+str(cfg["headless"]).lower(),
                    "-Dwidth="+str(cfg["viewport"]["width"]),"-Dheight="+str(cfg["viewport"]["height"]),
                    "-Dretries="+str(cfg["retries"]),"-Dshots="+cfg["screenshots"],"-Dseconds="+str(cfg["timeout"]),"-Dallure.results.directory=allure-results","test")
    write_files({**body["files"],"config.json":json.dumps(cfg)},folder)
    r["attempts"].append(attempt)
    save(r,"execution.started",{"id":attempt["id"]})
    from . import studio
    channel=None
    try:
        kind="automation" if body["engine"]=="python" else "selenium"
        channel=studio.Channel(studio.owners.pop(r["run_id"],None),r["run_id"],kind,folder)
        recorded=0
        recorded_bytes=0
        with (folder/"execution.log").open("w",encoding="utf8") as log:
            handoff = {}
            if cfg.get('scoped'):
                from .scope_vault import resolve
                policy = json.loads(body['files']['owner-scope.json'])
                from .target_scope import needs_vault
                tests = json.loads(body['files']['bindings.json'])['tests']
                if 'scope_revision' in policy and body['engine']=='python':
                    from .website_registry import permit
                    handoff['permit_file']=permit(policy)
                if body['engine'] == 'java':
                    handoff['bridge_review'] = dict(url=body['url'],policy=policy,timeout=cfg['timeout'],
                        cases={t['id']:t['actions'] for t in tests if t['id'] in ids and (not t.get('only_browsers') or 'chromium' in t['only_browsers'])})
                if 'login' in policy and needs_vault(tests, ids, cfg['browser']):
                    handoff['vault_value'] = resolve(r, policy)
            output = stream(cmd,folder,stop,min(cloud.execution_timeout_cap(),90+len(ids)*cfg["timeout"]*10), **handoff)
            handoff.clear()
            for raw in output:
                if isinstance(raw,int):
                    attempt["exit_code"] = raw
                    break
                # Only relay runner protocol and safe framework summaries.
                if raw.startswith("STUDIO ") and channel:
                    frame=json.loads(raw[7:])
                    if frame.get("interactive") and not attempt.get("assisted"):
                        attempt["assisted"]=True
                        save(r,"execution.handover",{"attempt":attempt["id"],"step":frame.get("step")})
                    channel.publish(frame)
                    if cfg["screenshots"]=="steps" and frame.get("test") in ids:
                        if recorded>=600 or recorded_bytes>=32*1024*1024:
                            attempt["recording_limited"]=True
                            continue
                        image=base64.b64decode(frame["jpeg"],validate=True)
                        name=f"live_{recorded:04}."+("png" if frame.get("format")=="png" else "jpg")
                        (folder/name).write_bytes(image)
                        snapshot={k:frame.get(k) for k in ("test","step","at","events","element","dom","interactive")}
                        snapshot.update(run_id=r["run_id"],attempt=attempt["id"],log_end=len(attempt["logs"]))
                        raw_snapshot=json.dumps(snapshot).encode()
                        (folder/(name+".json")).write_bytes(raw_snapshot)
                        attempt["frames"].append(dict(test=frame["test"],step=frame["step"],at=frame["at"],
                            frame=name,diagnostics=True,log_end=len(attempt["logs"])))
                        recorded+=1
                        recorded_bytes+=len(image)+len(raw_snapshot)
                    continue
                if raw.startswith("AERO "):
                    event = json.loads(raw[5:])
                    if event.get("test") and event["test"] not in ids:
                        raise Problem("Runner emitted an unselected test",502)
                    if "frame" in event:
                        event["log_end"]=len(attempt["logs"])
                        attempt["frames"].append(event)
                        kind = "execution.screenshot"
                    elif "status" in event:
                        require(event.get('test') in ids and event['status'] in ('passed','failed','skipped'), 'Invalid runner result',502)
                        attach(event,attempt)
                        attempt.setdefault("trials",[]).append(event)
                        if event.get('final') is not False:
                            attempt["results"][event["test"]] = event
                        agentlog.record(r,"execution",event["status"],attempt=attempt["id"],test=event["test"])
                        kind = "execution.test_result"
                    else:
                        attempt["activity"].append(event)
                        kind = "execution.step"
                elif re.match(r"^(\[INFO\] (Tests run:|BUILD |Total time:)|\d+ (passed|failed|skipped)|[.F]+$)",raw):
                    event = {"text":clean(raw[:300])}
                    kind = "log.appended"
                else:
                    continue
                line = json.dumps(event)
                print(line,file=log,flush=True)
                attempt["logs"].append(line)
                save(r,kind,dict(attempt=attempt["id"],**event))
        require(set(attempt["results"])==set(ids),"Incomplete runner results",502)
        failed = any(x["status"]=="failed" for x in attempt["results"].values())
        require((attempt["exit_code"]==0 and not failed) or (attempt["exit_code"]==1 and failed),
                "Runner exit code inconsistent with evidence",502)
        # Verify the runner's evidence claim against this attempt's persisted event log.
        for case in r["documents"]["body"]["cases"]:
            ident=case["id"]
            if attempt["results"].get(ident,{}).get("status")!="passed":continue
            for index,spec in enumerate(case.get("assertions") or [],1):
                if spec["kind"]!="evidence":continue
                step=next(i for i,a in enumerate(attempt["bindings"][ident],1)
                          if a["operation"]=="assert_ui" and a["value"]==str(index))
                rows=[json.loads(line) for line in (folder/"execution.log").read_text(encoding="utf8").splitlines()]
                matching=[x for x in rows if x.get("test")==ident and x.get("step")==step]
                shots=[x["frame"] for x in matching if str(x.get("frame","")).endswith(".png")]
                require(any(x.get("evidence_verified") is True for x in matching) and shots
                        and Path(shots[-1]).name==shots[-1] and (folder/shots[-1]).is_file()
                        and (folder/shots[-1]).read_bytes().startswith(bytes.fromhex("89504e470d0a1a0a")),
                        "Missing test-specific screenshot or evidence log",502)
        from .integrations import check_after_run
        check_after_run(r,attempt)
        attempt["status"]="completed"
    finally:
        if channel:
            channel.close()
        if attempt["status"]=="running":
            attempt["status"]="cancelled" if stop.is_set() else "blocked"
            for ident in ids:
                attempt["results"].setdefault(ident,dict(status=attempt["status"]))
        attempt["ended"]=time.time()
        summarize(r,attempt)
        save(r,"execution.completed",{"id":attempt["id"],"status":attempt["status"]})


def summarize(r,a):
    counts = Counter(v["status"] for v in a["results"].values())
    cases = r["documents"]["body"]["cases"]
    requirements=set(r["story"]["body"]["acceptance"])
    designed={c["requirement"] for c in cases}
    executed={c["requirement"] for c in cases if a["results"].get(c["id"],{}).get("status") in ("passed","failed")}
    total=len(cases)
    a["metrics"] = dict(counts=dict(counts),coverage=len(a["results"])/len(cases),
                        design_coverage=len(designed & requirements)/len(requirements),
                        executed_requirements=len(executed & requirements)/len(requirements),
                        execution_coverage=(counts["passed"]+counts["failed"])/total,
                        full_suite_pass_rate=counts["passed"]/total if len(a["results"])==total else None,
                        pass_rate=counts["passed"]/len(a["results"]),
                        full_suite=len(a["results"])==len(cases),duration=a["ended"]-a["started"])
    for k in ("priority","severity","suite"):
        a["metrics"][k]=dict(Counter((c[k]+" "+a["results"][c["id"]]["status"]) for c in cases if c["id"] in a["results"]))


def report(r):
    started=time.perf_counter()
    a = r["attempts"][-1]
    folder = FILES/r["run_id"]/a["id"]
    from .report_evidence import intervals, stage_members
    require(not a.get("pending_members") and not a.get("evidence_manifest") and not (folder/"manifest.json").exists(),
            "Finalized report is immutable; create a new attempt",409)
    summarize(r,a)
    classes = ROOT/"backend/target"
    statuses = {"passed":"PASS", "failed":"FAIL", "skipped":"SKIP"}
    require(all(v["status"] in statuses for v in a["results"].values()),"Report requires final test outcomes",409)
    # Snapshot accepted Zero-Debugging Companion notification evidence into this unsealed attempt
    comp_items = []
    seen_ids = set(a["results"]) | ({a["notification"]["test"]} if a.get("notification", {}).get("test") else set())
    for ev in r.get("mobile_companion_evidence", [])[:10]:
        tid = ev.get("test_id", "")
        if not tid or tid in seen_ids or not re.fullmatch(r"[\w-]+", tid):
            continue
        seen_ids.add(tid)
        elapsed_ms = int(ev["delivery_latency_ms"]) if isinstance(ev.get("delivery_latency_ms"), (int, float)) and ev["delivery_latency_ms"] >= 0 else 0
        start_ms = int(ev.get("challenge_issued_at_ms") or ev.get("observed_at_ms") or round(ev.get("imported_at", time.time()) * 1000))
        comp_items.append(dict(
            test=tid,
            passed=ev.get("status") == "passed",
            status=ev.get("status", "failed"),
            start_ms=start_ms,
            elapsed_ms=elapsed_ms,
            marker=ev.get("marker", ""),
            source_package=ev.get("source_package", ""),
            verification_origin=ev.get("verification_origin", "offline_imported_device_evidence"),
            signature_status=ev.get("signature_status", "unsigned_device_no_key"),
            evidence_id=ev.get("id", ""),
        ))
    if comp_items:
        a["companion_notifications"] = comp_items
    timings = intervals(a)
    rows = [f"{key}\t{statuses[value['status']]}\t{(stop-start)/1000:.3f} seconds\t{start}\t{stop}"
            for key,value in a["results"].items() for start,stop in [timings[key]]]
    mobile=a.get("notification",{})
    if isinstance(mobile.get("passed"),bool) and mobile.get("test"):
        from .db import digest
        key=mobile["test"]
        require(key not in a["results"],"Duplicate Android test identifier")
        elapsed=mobile["elapsed_ms"]
        result="passed" if mobile["passed"] else "failed"
        start=timings[key][0]
        identifier=digest([a["id"],key])[:32]
        item=dict(uuid=identifier,name=key,fullName=key,start=start,stop=start+elapsed,
                  status=result,stage="finished",description="Android assertion "+mobile["operation"])
        (folder/"allure-results"/(identifier+"-result.json")).write_text(json.dumps(item))
        rows.append(f"{key}\t{statuses[result]}\t{elapsed/1000:.3f} seconds\t{start}\t{start+elapsed}")
    for cm in a.get("companion_notifications", []):
        from .db import digest
        key = cm["test"]
        elapsed = cm["elapsed_ms"]
        result = "passed" if cm["passed"] else "failed"
        start = timings[key][0]
        identifier = digest([a["id"], key, cm.get("evidence_id", "")])[:32]
        item = dict(
            uuid=identifier,
            name=key,
            fullName=key,
            start=start,
            stop=start + elapsed,
            status=result,
            stage="finished",
            description=f"Zero-Debug Companion ({cm['verification_origin']}) · {cm['source_package']} · {cm['marker']} · sig={cm['signature_status']}",
        )
        (folder / "allure-results" / (identifier + "-result.json")).write_text(json.dumps(item))
        rows.append(f"{key}\t{statuses[result]}\t{elapsed/1000:.3f} seconds\t{start}\t{start+elapsed}")
    (folder/"outcomes.tsv").write_text("\n".join(rows))
    a.pop("validation",None)
    a.pop("checksums",None)
    a.pop("report_errors",None)
    a["reports"]={"log":"execution.log"}
    save(r,"report.started")
    for name,cmd,path in [
        ("extent",["java","-cp",f"{classes}/classes{os.pathsep}{classes}/dependency/*","Report","outcomes.tsv","extent.html",
                   str(round(a["started"]*1000)),str(round(a["ended"]*1000))],"extent.html"),
        ("allure",[ALLURE,"generate","allure-results","--single-file","--clean","-o","allure"],"allure/index.html")]:
        try:
            env = safe_env()
            if name == "allure":
                env["ALLURE_NO_ANALYTICS"] = "true"
            code = subprocess.run(cmd,cwd=folder,env=env,capture_output=True,timeout=90).returncode
            require(code==0 and (folder/path).is_file(),"Generation failed")
            a["reports"][name]=path
            save(r,"report.generated",{"name":name})
        except (OSError,Problem,subprocess.TimeoutExpired) as exc:
            component="Allure CLI" if name=="allure" else "Java ExtentReports adapter"
            a.setdefault("report_errors",{})[name]=component+" · "+type(exc).__name__
            save(r,"report.failed",{"name":name})
    require(len(a["reports"])==3,"Report dependency or generation failed",503)
    a["report_generation_ms"]=round((time.perf_counter()-started)*1000)
    from .validation import verify_report
    verify_report(r,a,folder,generated=True)
    stage_members(r,a,folder)
    save(r,"report.verified",{"attempt":a["id"]})


def comparison_context(r, attempt, defect):
    """Compare completed observations without sending page text or selector values."""
    test = defect["test"]
    results = attempt["results"]
    result = results[test]
    step = result.get("step")
    bindings = attempt.get("bindings", {})
    actions = bindings.get(test, [])
    context = {}
    if isinstance(step, int) and 1 <= step <= len(actions):
        action = actions[step-1]
        context["operation"] = action["operation"]
        context["same_action_failures"] = sum(
            other.get("status") == "failed" and other.get("step") == step
            and other.get("error") == result.get("error")
            and len(bindings.get(key, [])) >= step
            and bindings[key][step-1].get("operation") == action["operation"]
            and bindings[key][step-1].get("selector") == action.get("selector")
            for key, other in results.items())
    context["passed"] = sum(x.get("status") == "passed" for x in results.values())
    context["executed"] = sum(x.get("status") in ("passed", "failed") for x in results.values())
    for prior in reversed(r["attempts"][:r["attempts"].index(attempt)]):
        if (attempt.get("hash") and prior.get("hash") == attempt["hash"]
                and prior.get("status") == "completed" and test in prior["results"]):
            context["previous_same_revision"] = prior["results"][test]["status"]
            break
    return context


def classify_failure(r, attempt, defect):
    test=defect["test"]
    restriction=attempt.get("results",{}).get(test,{}).get("restriction")
    if restriction in ("authorization_revoked","challenge","session_expired","login_denied","scope_denied","access_denied","rate_limited","service_unavailable"):
        return dict(category="Environmental failure",confidence=1.0,reason="Browser stopped at "+restriction+". Review access before retrying.")
    context=comparison_context(r,attempt,defect)
    evidence=analyze(attempt,test)
    summary=evidence["reason"]
    if evidence["retries"] is not None:
        summary+=f' Tries {evidence["tries"]}, retries {evidence["retries"]}.'
    uncertain=dict(category="Uncertain finding",confidence=0.0,reason=summary)
    if evidence["kind"]=="locator":
        return dict(category="Locator failure",confidence=0.75,reason=summary)
    if evidence["kind"] in ("assertion","uncertain"):
        return uncertain
    if evidence["kind"]=="mismatch" and (not evidence.get("related_cases") and context.get("previous_same_revision")=="passed" and context["passed"]):
        # Only an independently corroborated mismatch is eligible for model review.
        context["observed_differs_from_expected"]=True
    else:
        return uncertain
    if not __import__("os").getenv("OPENAI_API_KEY"):
        return uncertain
    choice=ask(r, "agent06",
        "Suggest the most likely category, never assert proof. An expectation mismatch after a prior "
        "pass of identical automation with passing controls suggests a product regression. Repeated "
        "timeouts on the same input action before any assertion suggest a locator problem. A rejection "
        "matching the expected result is a pass. Use Uncertain finding when evidence is insufficient.",
        dict(finding=dict(test=test,retry_count=evidence["retries"]), comparison=context), Classification)
    # A model cannot author attempt history or invent observations.
    if (context.get("observed_differs_from_expected") and choice.get("category")=="Product defect"):
        return dict(category="Product defect",confidence=min(choice["confidence"],0.5),reason=summary+" Previous matching revision passed. Review for possible regression.")
    return uncertain


def incident_finding(detail):
    from .diagnostics import sanitize, summary
    detail = sanitize(detail)
    return dict(id=uid(), at=time.time(), category="Pipeline incident", product_defect=False,
                recovery_mode="review_before_manual_retry", automatic_recovery=False,
                error=summary(detail), diagnostic=detail)


def triage(r):
    a = r["attempts"][-1]
    mobile=a.get("notification",{})
    if mobile.get("passed") is False and mobile.get("test") and not any(
            d.get("test")==mobile["test"] and d.get("attempt")==a["id"] for d in r["defects"]):
        defect=dict(id=uid(),at=time.time(),attempt=a["id"],test=mobile["test"],
                    title="Android notification assertion",steps=["Repeat Android "+mobile["operation"]+" check"],
                    expected=mobile["operation"],observed="Assertion failed",priority="P1",
                    severity="High",category="Uncertain finding",failure_signature=[mobile["test"],0,"Android"],
                    notification_binding=mobile.get("binding"))
        r["defects"].append(defect)
        save(r,"defect.detected",{"id":defect["id"]})
    for case in r["documents"]["body"]["cases"]:
        result = a["results"].get(case["id"],{})
        if result.get("status")!="failed":
            continue
        defect = next((d for d in r["defects"] if d.get("attempt")==a["id"] and d.get("test")==case["id"]),None)
        if defect is None:
            defect = dict(id=uid(),at=time.time(),attempt=a["id"],test=case["id"],title=case["title"],steps=case["steps"],
                          expected=case["expected"],observed=str(result),priority=case["priority"],
                          analysis=analyze(a,case["id"]),
                          failure_signature=[case["id"],result.get("step"),result.get("error")],
                          severity=case["severity"],category="Uncertain finding")
            r["defects"].append(defect)
            save(r,"defect.detected",{"id":defect["id"]})
        if not defect.get("suggestion"):
            defect["suggestion"]=classify_failure(r,a,defect)
            save(r,"defect.classified")
