"""Tests for the Affirm ZT1 experiment-metrics update (Dec 10, 2026)."""

import pytest

from prototype_lab.experiment_metrics import Experiment


def seeded(control, treatment, **kw):
    exp = Experiment("pay-over-time-checkout",
                     "showing monthly price lifts checkout conversion", **kw)
    exp.record_many("control", *control)
    exp.record_many("treatment", *treatment)
    return exp


def test_scale_when_lift_clears_bar_and_guardrails_green():
    exp = seeded((200, 40, 1), (200, 52, 1))  # 20% -> 26% = +30% lift
    decision, reason = exp.decide()
    assert decision == "scale"
    assert "+30.0%" in reason
    assert exp.metrics()["relative_lift"] == 0.3
    assert exp.alert_level() == "ok"


def test_kill_when_treatment_hurts_conversion():
    exp = seeded((200, 40, 0), (200, 30, 0))  # 20% -> 15% = -25% lift
    assert exp.decide()[0] == "kill"


def test_keep_testing_until_min_exposures():
    exp = seeded((50, 10, 0), (50, 20, 0))  # big lift, too little data
    decision, reason = exp.decide()
    assert decision == "keep_testing"
    assert "50 exposures" in reason


def test_inconclusive_lift_keeps_testing():
    exp = seeded((200, 40, 0), (200, 41, 0))  # +2.5% lift
    assert exp.decide()[0] == "keep_testing"


def test_error_guardrail_breach_kills_and_pages_even_with_lift():
    exp = seeded((200, 40, 0), (200, 60, 10))  # +50% lift, 5% errors
    decision, reason = exp.decide()
    assert decision == "kill"
    assert "guardrail breached" in reason
    assert exp.alert_level() == "page"
    assert not all(g["ok"] for g in exp.guardrails())


def test_warn_level_between_warn_and_page_thresholds():
    exp = seeded((200, 40, 3), (200, 44, 0))  # control 1.5% errors
    assert exp.alert_level() == "warn"
    assert all(g["ok"] for g in exp.guardrails())


def test_no_control_baseline_keeps_testing():
    exp = seeded((200, 0, 0), (200, 10, 0))
    assert exp.metrics()["relative_lift"] is None
    assert exp.decide()[0] == "keep_testing"


def test_variant_metrics_rates():
    exp = seeded((100, 25, 2), (100, 25, 2))
    m = exp.variant_metrics("control")
    assert m == {"variant": "control", "exposures": 100, "conversions": 25,
                 "errors": 2, "conversion_rate": 0.25, "error_rate": 0.02}


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        Experiment("", "hypothesis")
    with pytest.raises(ValueError):
        Experiment("slug", "  ")
    exp = Experiment("slug", "hypothesis")
    with pytest.raises(ValueError):
        exp.record("sideways")
    with pytest.raises(ValueError):
        exp.record("control", converted=True, errored=True)
    with pytest.raises(ValueError):
        exp.record_many("control", 10, conversions=8, errors=5)
    with pytest.raises(ValueError):
        exp.variant_metrics("sideways")
