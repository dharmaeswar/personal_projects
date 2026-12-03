from ci_orchestrator.cache import BuildCache, content_hash
from ci_orchestrator.flaky import classify, find_flaky, flake_rate, quarantine
from ci_orchestrator.metrics import BuildMetrics
from ci_orchestrator.triage import triage


def test_content_hash_stable_and_order_independent():
    a = content_hash({"b.py": "x", "a.py": "y"})
    b = content_hash({"a.py": "y", "b.py": "x"})
    assert a == b
    assert content_hash({"a.py": "y"}) != a


def test_cache_hit_miss_and_rate():
    c = BuildCache()
    assert c.lookup("k") is None
    c.put("k", {"ok": True})
    assert c.lookup("k") == {"ok": True}
    assert c.misses == 1 and c.hits == 1
    assert c.hit_rate() == 0.5


def test_cache_evicts_oldest_when_full():
    c = BuildCache(max_entries=2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("c", 3)
    assert c.lookup("a") is None
    assert c.lookup("b") == 2


def test_flake_rate_and_classify():
    assert flake_rate([True, True, True]) == 0.0
    assert flake_rate([True, False, True, False]) == 0.5
    assert flake_rate([]) == 0.0
    assert classify([True, True]) == "stable-pass"
    assert classify([False, False]) == "broken"
    assert classify([True, False, True]) == "flaky"
    assert classify([]) == "no-data"


def test_find_flaky_and_quarantine():
    histories = {"t1": [True, False, True], "t2": [True, True], "t3": [False, False]}
    assert find_flaky(histories) == ["t1"]
    q = quarantine(["t1"])
    assert q == [{"test": "t1", "action": "quarantine-non-blocking"}]


def test_triage_infra_timeout_test_unknown():
    assert triage("ERROR: connection refused to worker").get("category") == "infra"
    assert triage("disk full: no space left on device").get("category") == "infra"
    assert triage("step timed out after 600s").get("category") == "timeout"
    assert triage("AssertionError: expected 5, got 3").get("category") == "test"
    assert triage("process exited with exit code 1").get("category") == "test"
    assert triage("something odd happened").get("category") == "unknown"


def test_metrics_summary_and_prometheus():
    m = BuildMetrics()
    m.record(10, 0, True)
    m.record(20, 5, True)
    m.record(30, 10, False)
    s = m.summary()
    assert s["steps"] == 3
    assert s["passed"] == 2
    assert abs(s["pass_rate"] - 2 / 3) < 1e-9
    assert s["mean_duration_s"] == 20
    assert s["p95_duration_s"] == 20
    assert abs(s["mean_queue_wait_s"] - 5.0) < 1e-9
    text = m.prometheus()
    assert "ci_steps_total 3" in text
    assert "ci_pass_rate 0.6667" in text
