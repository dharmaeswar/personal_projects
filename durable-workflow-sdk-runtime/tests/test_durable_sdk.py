import pytest
from durable_sdk import WorkflowEngine, NonDeterminismError, WorkflowFailed, activity, workflow
from durable_sdk.nondet import check_source
from durable_sdk.worker import Worker
from durable_sdk.history import History

def make():
    calls=[]
    @activity
    def add(a,b): calls.append((a,b)); return a+b
    @workflow
    def wf(ctx,x):
        y=ctx.execute_activity(add,x,1); ctx.sleep(5); return y+ctx.now()
    return calls,add,wf

def test_run_and_replay_no_rerun():
    calls,add,wf=make(); e=WorkflowEngine()
    assert e.start("w1",wf,10)==16.0; assert e.replay("w1",wf,10)==16.0; assert len(calls)==1

def test_nondeterminism_detected():
    calls,add,wf=make(); e=WorkflowEngine(); e.start("w1",wf,10)
    @workflow
    def changed(ctx,x): return ctx.execute_activity(add,x,2)
    # same activity name but missing timer -> result differs; add extra command:
    @workflow
    def extra(ctx,x):
        y=ctx.execute_activity(add,x,1); ctx.sleep(5); ctx.sleep(5); return y
    with pytest.raises(NonDeterminismError): e.replay("w1",extra,10)

def test_activity_retry_then_success():
    n={"c":0}
    @activity
    def flaky():
        n["c"]+=1
        if n["c"]<3: raise RuntimeError("boom")
        return "ok"
    @workflow
    def wf(ctx): return ctx.execute_activity(flaky,retries=3)
    assert WorkflowEngine().start("w",wf)=="ok"; assert n["c"]==3

def test_activity_exhausts_retries():
    @activity
    def bad(): raise RuntimeError("no")
    @workflow
    def wf(ctx): return ctx.execute_activity(bad,retries=1)
    with pytest.raises(WorkflowFailed): WorkflowEngine().start("w",wf)

def test_signal_and_side_effect_replay():
    e=WorkflowEngine()
    @workflow
    def wf(ctx):
        # signal pre-delivered via engine before start is simulated by side effect path
        return ctx.side_effect("id",lambda:"fixed")
    assert e.start("w",wf)=="fixed"; assert e.replay("w",wf)=="fixed"

def test_signal_wait():
    e=WorkflowEngine(); e.runs["w"]=__import__("durable_sdk.engine",fromlist=["_Run"])._Run("w")
    e.signal("w","approve",{"yes":True})
    @workflow
    def wf(ctx): return ctx.wait_signal("approve")
    # drive manually on pre-created run
    from durable_sdk.context import WorkflowContext
    assert wf(WorkflowContext(e,e.runs["w"]))=={"yes":True}

def test_deterministic_random_and_uuid():
    @workflow
    def wf(ctx): return (round(ctx.random(),6),ctx.uuid())
    e=WorkflowEngine(); a=e.start("w",wf); assert e.replay("w",wf)==a

def test_timer_validation_and_clock():
    @workflow
    def wf(ctx): ctx.sleep(10); ctx.sleep(5); return ctx.now()
    assert WorkflowEngine().start("w",wf)==15.0
    @workflow
    def bad(ctx): return ctx.sleep(-1)
    with pytest.raises(WorkflowFailed): WorkflowEngine().start("w2",bad)

def test_patch_versioning():
    @workflow
    def wf(ctx): return ctx.patched("v2")
    e=WorkflowEngine(); assert e.start("w",wf) is True; assert e.replay("w",wf) is True

def test_history_roundtrip_digest():
    calls,add,wf=make(); e=WorkflowEngine(); e.start("w",wf,1)
    h=e.runs["w"].history; h2=History.from_json(h.to_json()); assert h.digest()==h2.digest()

def test_nondet_lint():
    src="import time, random\ndef wf(ctx):\n    return time.time()+random.random()\n"
    f=check_source(src); assert {x["call"] for x in f}=={"time.time","random.random"}
    assert check_source("def wf(ctx): return ctx.now()")==[]

def test_worker_drain():
    calls,add,wf=make(); e=WorkflowEngine(); w=Worker(e); w.submit("a",wf,1); w.submit("b",wf,2)
    assert w.drain()=={"a":7.0,"b":8.0}
