from cost_optimizer.anomaly import detect_anomalies


def series(costs, start=1):
    return [("2026-11-%02d" % (start + i), cost) for i, cost in enumerate(costs)]


def test_flat_series_has_no_anomalies():
    assert detect_anomalies(series([100.0] * 14)) == []


def test_spike_after_stable_week_is_flagged():
    found = detect_anomalies(series([100.0] * 10 + [340.0, 105.0, 98.0]))
    assert len(found) == 1
    assert found[0]["date"] == "2026-11-11"
    assert found[0]["actual_usd"] == 340.0
    assert found[0]["expected_usd"] == 100.0
    assert found[0]["severity"] == "high"


def test_modest_rise_is_not_an_anomaly():
    assert detect_anomalies(series([100.0] * 10 + [130.0, 105.0])) == []


def test_medium_spike_below_two_x_is_medium_severity():
    found = detect_anomalies(series([100.0] * 10 + [160.0, 100.0]))
    assert len(found) == 1 and found[0]["severity"] == "medium"


def test_short_series_has_no_baseline_and_no_anomalies():
    assert detect_anomalies(series([100.0, 500.0, 100.0])) == []
