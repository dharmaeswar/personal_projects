import pytest

from release_automation.slo import (
    SLO,
    WindowStats,
    alert_decision,
    burn_rate,
    demo,
    error_budget,
    production_readiness,
)


def test_slo_rejects_bad_target():
    with pytest.raises(ValueError):
        SLO("svc", target=1.0)
    with pytest.raises(ValueError):
        SLO("svc", target=0.0)


def test_window_stats_validation():
    with pytest.raises(ValueError):
        WindowStats(10, 11, window_hours=1)
    with pytest.raises(ValueError):
        WindowStats(-1, 0, window_hours=1)


def test_error_budget_healthy():
    slo = SLO("checkout-api", target=0.999)
    report = error_budget(slo, WindowStats(1_000_000, 400, 24))
    assert report.availability == pytest.approx(0.9996)
    assert report.budget_consumed_ratio == pytest.approx(0.4)
    assert report.budget_remaining_ratio == pytest.approx(0.6)
    assert not report.exhausted


def test_error_budget_exhausted():
    slo = SLO("checkout-api", target=0.999)
    report = error_budget(slo, WindowStats(100_000, 200, 24))
    assert report.budget_consumed_ratio == pytest.approx(2.0)
    assert report.budget_remaining_ratio == 0.0
    assert report.exhausted


def test_burn_rate_one_at_budget_pace():
    slo = SLO("svc", target=0.99)
    assert burn_rate(slo, WindowStats(10_000, 100, 1)) == pytest.approx(1.0)


def test_zero_traffic_is_zero_burn():
    slo = SLO("svc", target=0.999)
    assert burn_rate(slo, WindowStats(0, 0, 1)) == 0.0


def test_alert_pages_on_fast_and_slow_burn():
    slo = SLO("checkout-api", target=0.999)
    decision = alert_decision(
        slo, WindowStats(50_000, 1_500, 1), WindowStats(300_000, 4_500, 6)
    )
    assert decision.severity == "page"
    assert decision.fast_burn == pytest.approx(30.0)
    assert decision.slow_burn == pytest.approx(15.0)


def test_alert_ticket_on_elevated_burn():
    slo = SLO("svc", target=0.999)
    decision = alert_decision(
        slo, WindowStats(100_000, 400, 6), WindowStats(1_000_000, 1_500, 72)
    )
    assert decision.severity == "ticket"


def test_alert_none_when_healthy():
    slo = SLO("svc", target=0.999)
    decision = alert_decision(
        slo, WindowStats(100_000, 50, 1), WindowStats(600_000, 300, 6)
    )
    assert decision.severity == "none"


def test_fast_spike_alone_does_not_page():
    # Fast window burns hard but slow window is fine: no page.
    slo = SLO("svc", target=0.999)
    decision = alert_decision(
        slo, WindowStats(10_000, 200, 1), WindowStats(600_000, 300, 6)
    )
    assert decision.severity != "page"


def _readiness(**overrides):
    kwargs = dict(
        has_metrics=True, has_tracing=True, has_structured_logging=True,
        has_alerts=True, slo=SLO("svc"), has_canary_rollout=True,
        has_automated_rollback=True, oncall_owner="svc-oncall",
        runbook_url="runbooks/svc.md",
    )
    kwargs.update(overrides)
    return production_readiness("svc", **kwargs)


def test_readiness_all_pass():
    report = _readiness()
    assert report.ready
    assert report.score == 1.0
    assert len(report.checks) == 9


def test_readiness_gaps_lower_score():
    report = _readiness(has_tracing=False, slo=None, oncall_owner=None)
    assert not report.ready
    assert report.score == pytest.approx(6 / 9)
    failed = {c.name for c in report.checks if not c.passed}
    assert failed == {"tracing", "slo", "oncall"}


def test_demo_lines():
    lines = demo()
    assert len(lines) == 3
    assert "PAGE" in lines[1]
