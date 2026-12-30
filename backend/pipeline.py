import json
import re
import threading
import time
from collections import defaultdict
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import interrupt, Command

from . import automation, execution, intelligence as ai
from .db import DB, require, read, save, eligible, invalidate, revise, uid
from .diagnostics import GraphStateError, capture, summary

locks = defaultdict(threading.Lock)
stops = {}
pauses = {}


class SanitizedSqliteSaver(SqliteSaver):
    def put_writes(self, config, writes, task_id, task_path=""):
        # LangGraph otherwise persists repr(exc), including provider payloads.
        writes = [(channel, "Pipeline failed; see the correlated run diagnostic." if channel == "__error__" else value)
                  for channel, value in writes]
        return super().put_writes(config, writes, task_id, task_path)


class State(TypedDict):
    run_id: str
    stage: int
    single: bool
    scope: dict


def perform(r,i,scope,stop):
    source = r["inputs"]
    policy=None
    if source.get('url'):
        from .web_access import consent
        from .db import Problem
        if i in (1, 2):
            # Requirement analysis (Agent 01) and test design (Agent 02) work even when
            # the website is inactive, restricted, or temporarily unavailable.
            try:
                policy = consent(r)
            except Problem:
                policy = None
        elif i in (3, 4):
            if i == 3:
                r.pop('direct_access', None)
            policy = consent(r, auto_local=True)
    if i==1:
        if source["source_mode"]=="prompt":
            require(source["prompt"]!="Describe the testing scope","Enter testing requirements")
        if source["source_mode"]=="upload":
            require("original" in r,"Import a source file first")
        if source["source_mode"]=="jira":
            require(source.get("issue"),"Select an authorized Jira story")
            r["original"]=ai.authorized_issue(r)
        evidence = source["prompt"] if source["source_mode"] == "prompt" else r["original"]
        if policy and source.get('source_mode')!='jira':
            evidence=dict(workflow=evidence,mode=policy['mode'],approved_operations=sorted({op for _,ops in policy['controls'].values() for op in ops}))
        story = ai.ask(r,"agent01","Derive a story preserving only supplied requirements. Respect the supplied website mode and permitted operations. Keep each navigation and asynchronous outcome observable. Identify assumptions. Preserve explicit display text verbatim in quotes on each applicable acceptance criterion. Do not invent UI labels.",
                       evidence,ai.Story)
        if source["source_mode"] == "jira":
            revision = r["story"]["revision"] + 1
            r["jira_derived"] = ai.digest([r["jira_consent"], dict(revision=revision, hash=ai.digest([revision, story, source]))])
        revise(r,"story",story)
    elif i==2:
        from .assertions import generated_design
        story = r["story"]["body"]
        source_text = source["prompt"] if source["source_mode"] == "prompt" else ""
        design = ai.ask(r,"agent02","Cover EVERY acceptance criterion in story.acceptance with at least one test case (never omit any acceptance criterion) using stable IDs. Include positive, "
            "negative, boundary and equivalence cases where grounded. Expected rejection counts as success. "
            "Use exact acceptance criterion text as requirement and synthetic data. Use realistic ordered interactions including waits and navigation where specified. Never include credentials. Put the business outcome in expected. "
            "For each case generate assertions in execution order. Each target is a short human description "
            "of an observable UI element and state, not a selector, HTML, XPath or invented label. "
            "Prefer visible, hidden, enabled, disabled or nonblank for observable state. For rejection check the "
            "specific validation feedback or prevented action. For sorted numeric lists use ascending or descending "
            "only when the direction is specified. Use separate checks for distinct outcomes. "
            "For example, for required email validation use kind visible, target email validation feedback, "
            "value null and upper null. Only include values required by the kind. Use upper only for range. "
            "Use only stated test data for values. Never infer exact labels, field formats, selectors, "
            "attributes, status codes or error messages. Use null for any unknown field needing human review. "
            "For a single explicitly quoted display requirement, copy it verbatim into expected_ui_text "
            "and use null assertions. Otherwise set expected_ui_text to null. Never copy business prose into it.",
            dict(story=story, user_requirements=source_text), ai.GeneratedDesign)
        design = generated_design(design, source_text)
        revise(r,"documents",validate_design(r,design))
    elif i==3:
        revise(r,"automation",automation.generate(r))
        automation.verify(r)
    elif i==4:
        execution.execute(r,scope,stop)
    elif i==5:
        execution.report(r)
    else:
        execution.triage(r)


def validate_design(r,design):
    cases = ai.Design.model_validate(design).model_dump(exclude_unset=True)["cases"]
    acceptance = r["story"]["body"]["acceptance"]
    norm = lambda s: re.sub(r'^[\s"\']+|[\s"\'.]+$', '', s).casefold()
    for c in cases:
        if c["requirement"] not in acceptance:
            matches = [a for a in acceptance if norm(a) == norm(c["requirement"])]
            if len(matches) == 1:
                c["requirement"] = matches[0]
    require(all(c["requirement"] in acceptance for c in cases),
            "Reference an exact acceptance criterion")
    from .db import require_design_coverage
    require_design_coverage(r, cases)
    return {"cases":cases}


def validate_state(state):
    if (not isinstance(state, dict) or not isinstance(state.get("run_id"), str)
            or type(state.get("stage")) is not int or not 1 <= state["stage"] <= 7
            or type(state.get("single")) is not bool or not isinstance(state.get("scope"), dict)):
        raise GraphStateError()


def graph(saver,stop,pause,context=None):
    context = context if context is not None else {}
    flow = StateGraph(State)

    def node(i):
        def run(state):
            context["agent"] = f"agent0{i}"
            validate_state(state)
            r = read(state["run_id"])
            context["run"] = r
            eligible(r,i)
            require(not stop.is_set(),"Cancelled",409)
            invalidate(r,i+1)
            r["status"]="running"
            agent = f"agent0{i}"
            a = r["agents"][agent]
            a.update(status="running",progress=0,startedAt=time.time())
            start = time.monotonic()
            from .agentlog import record
            record(r,agent,"started")
            save(r,"agent.started",{"agent":agent})
            try:
                perform(r,i,state["scope"],stop)
                require(not stop.is_set(),"Cancelled",409)
                a.update(status="completed",progress=100)
            except Exception as exc:
                a.update(status="cancelled" if stop.is_set() else "failed")
                context["failure"] = (exc, capture(exc,r,agent,cancelled=stop.is_set()))
                raise
            finally:
                a.pop("startedAt",None)
                a["durationMs"]+=round(1000*(time.monotonic()-start))
                r["status"]="running"
                payload = {"agent":agent}
                if a["status"] in ("failed","cancelled"):
                    payload["diagnostic"] = context["failure"][1]
                else:
                    record(r,agent,a["status"],round(1000*(time.monotonic()-start)))
                save(r,"agent."+a["status"],payload)
            return {"stage":i+1}
        return run

    def route(state):
        validate_state(state)
        i = state["stage"]
        context["agent"] = f"agent0{i}" if i <= 6 else "pipeline"
        if i>6:
            return END
        if pause.is_set():
            return "pause"
        if i in (3,4):
            k = "documents" if i==3 else "automation"
            if read(state["run_id"])["approvals"][k]["status"]!="approved":
                return "gate"
        return f"agent0{i}"

    def gate(state):
        validate_state(state)
        interrupt({"stage":state["stage"]})
        eligible(read(state["run_id"]),state["stage"])
        return {"stage":state["stage"]}

    def wait(state):
        interrupt({"paused":True})
        return {"stage":state["stage"]}

    flow.add_conditional_edges(START,route)
    for name,fn in (("gate",gate),("pause",wait)):
        flow.add_node(name,fn)
        flow.add_conditional_edges(name,route)
    for i in range(1,7):
        name=f"agent0{i}"
        flow.add_node(name,node(i))
        flow.add_conditional_edges(name,lambda s: END if s["single"] else route(s))
    return flow.compile(checkpointer=saver)


def worker(rid,initial,thread):
    context = {"agent":"pipeline"}
    stop = None
    try:
        context["run"] = read(rid)
        stop = stops[rid]
        with SanitizedSqliteSaver.from_conn_string(str(DB.with_suffix(".checkpoints.sqlite"))) as saver:
            pipeline = graph(saver,stop,pauses[rid],context)
            result = pipeline.invoke(initial,{"configurable":{"thread_id":thread}})
        validate_state(result)
        if result["run_id"] != rid:
            raise GraphStateError()
        r=read(rid)
        context["run"] = r
        require(not stop.is_set(),"Cancelled",409)
        if result.get("__interrupt__"):
            r["status"]="paused" if result["__interrupt__"][0].value.get("paused") else "awaiting_approval"
            if r["status"]=="awaiting_approval":
                r["waiting_since"]=time.time()
            save(r,"approval.required" if r["status"]=="awaiting_approval" else "run.paused")
        else:
            r["status"]="completed" if all(a["status"]=="completed" for a in r["agents"].values()) else "ready"
            save(r,"run."+r["status"])
    except Exception as exc:
        cancelled = stop is not None and stop.is_set()
        r = context.get("run")
        persistent = isinstance(r,dict)
        if not persistent:
            r = {"run_id":rid,"agents":{},"attempts":[]}
        failure = context.get("failure")
        detail = failure[1] if failure and failure[0] is exc else capture(exc,r,context["agent"],cancelled)
        r["status"] = "cancelled" if cancelled else "failed"
        r["error_details"] = detail
        r["error"] = summary(detail)
        agents = r.get("agents")
        agent = agents.get(detail["agent"]) if isinstance(agents,dict) else None
        if isinstance(agent,dict):
            agent.update(status=r["status"])
            agent.pop("startedAt",None)
        if not cancelled:
            r.setdefault("incidents",[]).append(execution.incident_finding(detail))
        from .agentlog import record
        try:
            record(r,detail["agent"],r["status"],diagnostic=detail)
        except Exception:
            r["logging_error"] = "Diagnostic logging unavailable. Check the local Log4j worker."
        if persistent:
            try:
                save(r,"run."+r["status"],{"message":r["error"],"diagnostic":detail})
            except Exception:
                r["persistence_error"] = "Failure state could not be saved. Check local database availability."
        return detail
    finally:
        stops.pop(rid,None)
        pauses.pop(rid,None)
        lock = locks.get(rid)
        if lock is not None and lock.locked():
            lock.release()


def start(r,stage=None,scope=None,resume=False):
    from . import cloud
    require(len(stops) < cloud.max_concurrent_runs(),
            f"Concurrency limit reached ({cloud.max_concurrent_runs()} active runs). Wait for a running job to finish.", 429)
    rid = r["run_id"]
    single = stage is not None
    if not stage:
        stage = next((i for i in range(1,7) if r["agents"][f"agent0{i}"]["status"]!="completed"),7)
        require(stage<=6,"Pipeline complete. Choose a rerun.",409)
    if single or resume:
        eligible(r,stage)
    if stage==4 and (single or resume):
        execution.select(r,scope or {})
    if resume and r["status"] in ("paused","awaiting_approval"):
        initial=Command(resume=True)
    else:
        initial=State(run_id=rid,stage=stage,single=single,scope=scope or {})
        r["thread"]=uid()
    if "waiting_since" in r:
        r["waiting"]+=time.time()-r.pop("waiting_since")
    r["status"]="running"
    r.pop("error",None)
    r.pop("error_details",None)
    r.pop("persistence_error",None)
    save(r,"run.started")
    stops[rid]=threading.Event()
    pauses[rid]=threading.Event()
    threading.Thread(target=worker,args=(rid,initial,r["thread"]),daemon=True).start()
