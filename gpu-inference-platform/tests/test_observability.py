from inference_platform.observability import Metrics, percentile


def test_percentile_nearest_rank():
    samples = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert percentile(samples, 50) == 5
    assert percentile(samples, 95) == 10
    assert percentile(samples, 100) == 10
    assert percentile([], 50) is None


def test_counters_and_events():
    metrics = Metrics()
    metrics.count("scheduled")
    metrics.count("scheduled")
    metrics.log("request.scheduled", request="r1", warm=True)
    assert metrics.counters["scheduled"] == 2
    assert metrics.counters["request.scheduled"] == 1
    assert metrics.events[0]["request"] == "r1"


def test_latency_summary():
    metrics = Metrics()
    for seconds in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]:
        metrics.observe_latency("schedule", float(seconds))
    summary = metrics.latency_summary("schedule")
    assert summary["count"] == 10
    assert summary["p50"] == 5
    assert summary["p95"] == 10
    assert summary["max"] == 10


def test_latency_summary_none_when_empty():
    assert Metrics().latency_summary("schedule") is None


def test_negative_latency_rejected():
    metrics = Metrics()
    try:
        metrics.observe_latency("schedule", -1.0)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_to_json_round_trips():
    metrics = Metrics()
    metrics.count("scheduled")
    metrics.observe_latency("schedule", 2.0)
    import json
    data = json.loads(metrics.to_json())
    assert data["counters"]["scheduled"] == 1
    assert data["latencies"]["schedule"]["count"] == 1
