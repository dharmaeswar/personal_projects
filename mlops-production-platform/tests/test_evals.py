import pytest

from mlops.evals import dataset_fingerprint, offline_eval, online_eval, promotion_gate

CASES = [{"expected": "a", "actual": "a"}, {"expected": "b", "actual": "b"},
         {"expected": "c", "actual": "x"}, {"expected": "d", "actual": "d"}]
EVENTS = [{"error": False, "latency_ms": 100 + i, "cost_usd": 0.01}
          for i in range(20)]


def test_offline_accuracy_and_fingerprint():
    r = offline_eval(CASES)
    assert r.n == 4 and r.accuracy == 0.75
    assert r.fingerprint == dataset_fingerprint(CASES)
    assert dataset_fingerprint(CASES) != dataset_fingerprint(CASES[:2])


def test_offline_empty_raises():
    with pytest.raises(ValueError):
        offline_eval([])


def test_online_metrics():
    r = online_eval(EVENTS)
    assert r.n == 20 and r.error_rate == 0.0
    assert r.p95_latency_ms == 119.0 and abs(r.mean_cost_usd - 0.01) < 1e-9


def test_online_empty_raises():
    with pytest.raises(ValueError):
        online_eval([])


def test_gate_promotes_when_all_pass():
    good = offline_eval([{"expected": "a", "actual": "a"}] * 10)
    out = promotion_gate(good, online_eval(EVENTS))
    assert out["promote"] is True and out["reasons"] == []


def test_gate_blocks_each_failure():
    bad_off = offline_eval(CASES)  # 0.75 accuracy
    bad_on = online_eval([{"error": True, "latency_ms": 9000, "cost_usd": 1.0}])
    out = promotion_gate(bad_off, bad_on)
    assert out["promote"] is False and len(out["reasons"]) == 4
