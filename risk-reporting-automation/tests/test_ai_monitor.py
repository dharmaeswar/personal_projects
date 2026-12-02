"""Tests for the AI-enabled monitoring layer (anomaly detection, triage, KRIs)."""

from __future__ import annotations

from risk_reporting.ai_monitor import (
    Z_THRESHOLD,
    Anomaly,
    UtilisationPoint,
    classify_exception,
    control_metrics,
    detect_anomalies,
    generate_utilisation_history,
    triage_exceptions,
)
from risk_reporting.limits import LimitResult


def _series(values, desk="Rates", risk_type="VaR"):
    return [UtilisationPoint(date=f"2026-11-{i + 1:02d}", desk=desk,
                             risk_type=risk_type, utilisation=v)
            for i, v in enumerate(values)]


# --- anomaly detection ---

def test_spike_flagged():
    points = _series([0.70] * 10 + [1.30])
    found = detect_anomalies(points)
    assert len(found) == 1
    assert found[0].direction == "SPIKE"
    assert found[0].utilisation == 1.30


def test_drop_flagged():
    points = _series([0.70] * 10 + [0.20])
    found = detect_anomalies(points)
    assert len(found) == 1
    assert found[0].direction == "DROP"


def test_flat_series_no_anomaly():
    assert detect_anomalies(_series([0.70] * 12)) == []


def test_small_move_not_flagged():
    points = _series([0.70] * 10 + [0.74])
    assert detect_anomalies(points) == []


def test_too_little_history_skipped():
    points = _series([0.70, 0.71, 0.69, 1.50])
    assert detect_anomalies(points) == []


def test_flat_history_jump_flagged():
    # A jump off a perfectly flat history still flags (std floor),
    # while a flat series with no change does not.
    points = _series([0.70] * 10 + [1.30])
    found = detect_anomalies(points)
    assert len(found) == 1 and found[0].z_score > Z_THRESHOLD
    assert detect_anomalies(_series([0.70] * 11)) == []


def test_groups_are_independent():
    a = _series([0.70] * 10 + [1.30], desk="Rates", risk_type="VaR")
    b = _series([0.70] * 11, desk="FX", risk_type="DV01")
    found = detect_anomalies(a + b)
    assert len(found) == 1 and found[0].desk == "Rates"


def test_planted_history_cases_found():
    history = generate_utilisation_history()
    found = detect_anomalies(history)
    planted = {(a.desk, a.risk_type, a.date) for a in found}
    assert ("Rates", "VaR", "2026-11-24") in planted
    assert ("FX", "DV01", "2026-11-18") in planted


def test_history_is_deterministic():
    assert generate_utilisation_history() == generate_utilisation_history()
    assert len(generate_utilisation_history()) == 30 * 5 * 4


# --- triage ---

def test_classify_limit_breach():
    cat, action = classify_exception("limit breach: utilisation 130.0%")
    assert cat == "LIMIT_BREACH"
    assert "desk head" in action


def test_classify_liquidity_stress():
    cat, _ = classify_exception("liquidity stress breach in Severe scenario")
    assert cat == "LIQUIDITY_STRESS"


def test_classify_data_quality():
    cat, _ = classify_exception("negative exposure -1200.0")
    assert cat == "DATA_QUALITY"
    cat, _ = classify_exception("desk with no limit defined")
    assert cat == "DATA_QUALITY"


def test_classify_other():
    cat, action = classify_exception("something nobody has seen before")
    assert cat == "OTHER"
    assert "manual review" in action


def test_triage_sorts_highest_priority_first():
    items = [
        {"desk": "FX", "risk_type": "VaR", "reason": "limit breach: utilisation 110.0%",
         "severity": "HIGH"},
        {"desk": "Rates", "risk_type": "VaR",
         "reason": "limit breach: utilisation 160.2%", "severity": "HIGH"},
        {"desk": "Credit", "risk_type": "DV01", "reason": "negative exposure -5",
         "severity": "MEDIUM"},
    ]
    ranked = triage_exceptions(items)
    assert ranked[0].desk == "Rates" and ranked[0].priority == 4
    assert ranked[1].desk == "FX" and ranked[1].priority == 3
    assert ranked[2].category == "DATA_QUALITY"


def test_triage_priority_caps_at_five():
    items = [{"desk": "FX", "risk_type": "VaR",
              "reason": "limit breach: utilisation 999.0%", "severity": "HIGH"}]
    assert triage_exceptions(items)[0].priority <= 5


# --- control metrics ---

def test_control_metrics_counts():
    results = [
        LimitResult("Rates", "VaR", 13_000_000, 10_000_000, 1.3, "BREACH"),
        LimitResult("FX", "VaR", 9_500_000, 10_000_000, 0.95, "WARNING"),
        LimitResult("Credit", "VaR", 5_000_000, 10_000_000, 0.5, "OK"),
    ]

    class Stress:
        def __init__(self, scenario, status):
            self.scenario, self.status = scenario, status

    metrics = control_metrics(results, [Stress("Severe", "BREACH")],
                              [{"severity": "HIGH"}])
    assert metrics["limits_checked"] == 3
    assert metrics["breaches"] == 1
    assert metrics["warnings"] == 1
    assert metrics["breach_rate_pct"] == 33.3
    assert metrics["open_exceptions"] == 1
    assert metrics["stress_breaches"] == ["Severe"]
