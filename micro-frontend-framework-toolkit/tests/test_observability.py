import pytest

from mfe.observability import FrontendObservability


def test_unknown_metric_rejected():
    obs = FrontendObservability()
    with pytest.raises(ValueError):
        obs.record("/home", "FCP", 100)


def test_route_report_percentiles():
    obs = FrontendObservability()
    for value in [1000, 1200, 1400, 1600, 1800, 2000, 2200, 2400, 2600, 4000]:
        obs.record("/billing", "LCP", value)
    report = obs.route_report("/billing")["LCP"]
    assert report["samples"] == 10
    assert report["p50"] == 2000
    assert report["p95"] == 4000
    assert report["over_budget"] == 2  # 2600 and 4000 exceed 2500


def test_violations_list_over_budget_samples():
    obs = FrontendObservability()
    obs.record("/billing", "INP", 150)
    obs.record("/billing", "INP", 350)
    obs.record("/home", "CLS", 0.25)
    violations = obs.violations()
    assert len(violations) == 2
    assert any("INP 350" in v for v in violations)
    assert any("CLS 0.25" in v for v in violations)


def test_empty_route_report():
    assert FrontendObservability().route_report("/nowhere") == {}


def test_error_counts_deduplicate():
    obs = FrontendObservability()
    obs.record_error("/billing", "chunk load failed")
    obs.record_error("/billing", "chunk load failed")
    obs.record_error("/billing", "timeout")
    summary = obs.error_summary()
    assert summary[0] == {
        "route": "/billing",
        "message": "chunk load failed",
        "count": 2,
    }
    assert summary[1]["count"] == 1
