from ops.aws_automation_workflow import Queue, Notifier, Metrics, Step, Workflow, ToolGuard, demo

def test_idempotent_send():
    q=Queue(); assert q.send({"a":1},"k"); assert not q.send({"a":1},"k"); assert q.depth()==1
def test_visibility_timeout():
    q=Queue(visibility_timeout=10); q.send({},"k"); m=q.receive(now=0); assert m
    assert q.receive(now=5) is None; assert q.receive(now=11) is m
def test_dlq_after_max_receives():
    q=Queue(max_receives=1,visibility_timeout=0); q.send({},"k")
    q.receive(now=0); q.receive(now=1); q.receive(now=2); assert len(q.dlq)==1
def test_ack_removes():
    q=Queue(); q.send({},"k"); m=q.receive(); assert q.ack(m); assert q.depth()==0
def test_notifier_fanout():
    n=Notifier(); got=[]; n.subscribe("t",lambda p:got.append(p)); n.publish("t",{"x":1}); assert got==[{"x":1}]
def test_metrics_alarm():
    m=Metrics(); m.put("latency",100); m.put("latency",300)
    assert m.average("latency")==200; assert m.alarm("latency",150)=="ALARM"; assert m.alarm("latency",250)=="OK"
def test_workflow_success():
    wf=Workflow([Step("a",lambda s:{**s,"a":1}),Step("b",lambda s:{**s,"b":2})])
    r=wf.run({}); assert r["status"]=="SUCCEEDED"; assert r["state"]=={"a":1,"b":2}
def test_workflow_retry_then_success():
    calls={"n":0}
    def flaky(s):
        calls["n"]+=1
        if calls["n"]<3: raise ValueError("boom")
        return s
    r=Workflow([Step("flaky",flaky,max_retries=3)]).run({}); assert r["status"]=="SUCCEEDED"
def test_workflow_failure_notifies():
    n=Notifier(); alerts=[]; n.subscribe("failures",lambda p:alerts.append(p))
    def bad(s): raise RuntimeError("nope")
    r=Workflow([Step("bad",bad,max_retries=1)],notifier=n).run({})
    assert r["status"]=="FAILED"; assert alerts and alerts[0]["step"]=="bad"
def test_tool_guard_allowlist():
    g=ToolGuard(["search"]); assert g.call("search",{})["ok"]; assert not g.call("delete",{})["ok"]
def test_tool_guard_destructive_needs_approval():
    g=ToolGuard(["delete"],destructive=["delete"])
    assert not g.call("delete",{})["ok"]; assert g.call("delete",{},approved=True)["ok"]
def test_tool_guard_bad_args_and_audit():
    g=ToolGuard(["search"]); assert not g.call("search","x")["ok"]; assert g.audit
def test_demo():
    d=demo(); assert d["workflow"]=="SUCCEEDED"; assert d["queue_depth"]==0; assert d["dlq"]==0
