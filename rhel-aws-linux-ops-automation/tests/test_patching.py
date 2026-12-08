import pytest

from rhel_ops.patching import PatchPlan


def test_all_batches_pass_completes():
    plan = PatchPlan("PP-1", [f"h-{i}" for i in range(1, 9)], "RHSA-1")
    health = {f"h-{i}": True for i in range(1, 9)}
    report = plan.run(health)
    assert report["status"] == "complete"
    assert len(report["applied"]) == 8
    assert report["rolled_back"] == []
    assert report["untouched"] == []


def test_failed_gate_stops_and_rolls_back_batch():
    hosts = [f"h-{i}" for i in range(1, 9)]
    plan = PatchPlan("PP-2", hosts, "RHSA-1")
    health = {h: True for h in hosts}
    health["h-2"] = False  # fails inside the 25% batch (canary h-1 passed)
    report = plan.run(health)
    assert report["status"] == "stopped"
    assert report["failed_gate"] == 1
    assert report["rolled_back"] == ["h-2"]
    # later batches never touched
    assert set(report["untouched"]) == set(hosts[2:])
    assert report["applied"] == ["h-1"]  # canary passed


def test_canary_failure_rolls_back_only_canary():
    hosts = [f"h-{i}" for i in range(1, 5)]
    plan = PatchPlan("PP-3", hosts, "RHSA-1")
    health = {h: True for h in hosts}
    health["h-1"] = False
    report = plan.run(health)
    assert report["status"] == "stopped"
    assert report["failed_gate"] == 0
    assert report["applied"] == []
    assert len(report["untouched"]) == 3


def test_empty_plan_rejected():
    with pytest.raises(ValueError, match="at least one host"):
        PatchPlan("PP-4", [], "RHSA-1")


def test_duplicate_hosts_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        PatchPlan("PP-5", ["h-1", "h-1"], "RHSA-1")


def test_second_run_rejected():
    plan = PatchPlan("PP-6", ["h-1"], "RHSA-1")
    plan.run({"h-1": True})
    with pytest.raises(ValueError, match="already complete"):
        plan.run({"h-1": True})


def test_batches_cover_all_hosts_once():
    hosts = [f"h-{i}" for i in range(1, 11)]
    plan = PatchPlan("PP-7", hosts, "RHSA-1")
    flat = [h for batch in plan.batches() for h in batch]
    assert sorted(flat) == sorted(hosts)
    assert len(plan.batches()) == 3
