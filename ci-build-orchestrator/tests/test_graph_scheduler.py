import sys

from ci_orchestrator.graph import BuildGraph, BuildStep
from ci_orchestrator.scheduler import makespan, schedule


def _graph():
    g = BuildGraph()
    g.add(BuildStep("a", "cmd a", duration_s=10))
    g.add(BuildStep("b", "cmd b", deps=["a"], duration_s=20))
    g.add(BuildStep("c", "cmd c", deps=["a"], duration_s=30))
    g.add(BuildStep("d", "cmd d", deps=["b", "c"], duration_s=5))
    return g


def test_order_respects_dependencies():
    order = _graph().order()
    assert order.index("a") < order.index("b")
    assert order.index("a") < order.index("c")
    assert order.index("b") < order.index("d")
    assert order.index("c") < order.index("d")


def test_order_is_deterministic():
    assert _graph().order() == _graph().order()


def test_cycle_raises():
    g = BuildGraph()
    g.add(BuildStep("x", "cmd", deps=["y"]))
    g.add(BuildStep("y", "cmd", deps=["x"]))
    try:
        g.order()
    except ValueError as e:
        assert "cycle" in str(e)
    else:
        raise AssertionError("cycle not detected")


def test_unknown_dependency_raises():
    g = BuildGraph()
    g.add(BuildStep("x", "cmd", deps=["missing"]))
    try:
        g.order()
    except ValueError as e:
        assert "unknown step" in str(e)
    else:
        raise AssertionError("unknown dep not detected")


def test_duplicate_step_raises():
    g = BuildGraph()
    g.add(BuildStep("x", "cmd"))
    try:
        g.add(BuildStep("x", "cmd"))
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate not detected")


def test_ready_returns_only_unblocked_steps():
    g = _graph()
    assert g.ready(set()) == ["a"]
    assert g.ready({"a"}) == ["b", "c"]
    assert g.ready({"a", "b", "c"}) == ["d"]


def test_scheduler_runs_dependent_steps_after_deps():
    jobs = schedule(_graph(), workers=2)
    by_step = {j.step: j for j in jobs}
    assert by_step["b"].start_s >= by_step["a"].end_s
    assert by_step["c"].start_s >= by_step["a"].end_s
    assert by_step["d"].start_s >= max(by_step["b"].end_s, by_step["c"].end_s)


def test_scheduler_parallel_steps_share_makespan():
    g = BuildGraph()
    g.add(BuildStep("a", "cmd", duration_s=100))
    g.add(BuildStep("b", "cmd", duration_s=100))
    jobs = schedule(g, workers=2)
    assert makespan(jobs) == 100
    assert {j.worker for j in jobs} == {0, 1}


def test_scheduler_never_overlaps_jobs_on_one_worker():
    jobs = schedule(_graph(), workers=1)
    by_worker = {}
    for j in jobs:
        by_worker.setdefault(j.worker, []).append(j)
    for w, js in by_worker.items():
        ordered = sorted(js, key=lambda j: j.start_s)
        for prev, nxt in zip(ordered, ordered[1:]):
            assert nxt.start_s >= prev.end_s


def test_scheduler_prefers_high_priority_ready_step():
    g = BuildGraph()
    g.add(BuildStep("slow", "cmd", duration_s=50, priority=0))
    g.add(BuildStep("fast", "cmd", duration_s=10, priority=5))
    jobs = schedule(g, workers=1)
    assert jobs[0].step == "fast"
