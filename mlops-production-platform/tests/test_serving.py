import random

from mlops.serving import ServingService


def _service(canary=0.0):
    rng = random.Random(11)
    baseline = [rng.gauss(0, 1) for _ in range(200)]
    return ServingService(lambda f: 1 if f[0] > 0 else 0,
                          baseline_features=baseline, canary_share=canary)


def test_all_traffic_to_production_without_canary():
    svc = _service()
    for i in range(20):
        assert svc.predict(f"req-{i}", [1.0])["version"] == "v1"


def test_canary_routing_is_deterministic():
    svc = _service(canary=0.5)
    svc.candidate_version = "v2"
    first = {f"req-{i}": svc.predict(f"req-{i}", [1.0])["version"]
             for i in range(50)}
    second = {f"req-{i}": svc.predict(f"req-{i}", [1.0])["version"]
              for i in range(50)}
    assert first == second
    assert set(first.values()) == {"v1", "v2"}


def test_drift_detected_on_shifted_features():
    svc = _service()
    rng = random.Random(7)
    for i in range(30):
        svc.predict(f"req-{i}", [rng.gauss(5, 1)])
    health = svc.health()
    assert health["healthy"] is False
    assert any("drift" in p for p in health["problems"])


def test_no_drift_on_baseline_features():
    svc = _service()
    rng = random.Random(7)
    for i in range(300):
        svc.predict(f"req-{i}", [rng.gauss(0, 1)])
    assert svc.health()["healthy"] is True


def test_error_rate_flagged():
    svc = ServingService(lambda f: 1 / 0, baseline_features=[0.0])
    for i in range(10):
        svc.predict(f"req-{i}", [1.0])
    assert svc.error_rate("v1") == 1.0
    assert svc.health()["healthy"] is False


def test_rollback_promotes_candidate():
    svc = _service(canary=0.5)
    svc.candidate_version = "v2"
    assert svc.rollback() == "v2"
    assert svc.candidate_version is None
    assert svc.predict("req-x", [1.0])["version"] == "v2"


def test_p95_latency_reported():
    svc = _service()
    for i in range(20):
        svc.predict(f"req-{i}", [1.0, 2.0])
    assert svc.p95_latency("v1") > 0
