"""Tests for customer self-service diagnostics."""

from support_quality.diagnostics import (
    TelemetryEvent,
    classify_signal,
    diagnose,
    generate_telemetry,
)


def _event(signal, warehouse="compute_wh", duration_ms=1000, severity="medium"):
    return TelemetryEvent(
        event_id="evt-test",
        signal=signal,
        warehouse=warehouse,
        duration_ms=duration_ms,
        error_code="TEST",
        message=f"{signal} test event",
        severity=severity,
    )


def test_classify_known_signals():
    cases = {
        "query_timeout": "query performance",
        "slow_query": "query performance",
        "warehouse_overload": "warehouse capacity",
        "connection_failure": "connectivity",
        "auth_error": "authentication",
        "credit_exhaustion": "credits and billing",
    }
    for signal, category in cases.items():
        result = classify_signal(_event(signal))
        assert result.category == category
        assert result.likely_cause is not None
        assert result.steps


def test_classify_unknown_signal_is_never_guessed():
    result = classify_signal(_event("something_new"))
    assert result.category == "unknown"
    assert result.likely_cause is None
    assert result.kb_query == ""


def test_generate_telemetry_is_deterministic():
    first = generate_telemetry(seed=23, n=120)
    second = generate_telemetry(seed=23, n=120)
    assert first == second
    assert len(first) == 121  # 120 generated + 1 planted unknown


def test_generate_telemetry_plants_one_unknown():
    events = generate_telemetry(seed=23, n=120)
    unknowns = [e for e in events if e.signal == "unknown_signal"]
    assert len(unknowns) == 1


def test_diagnose_groups_by_category_and_warehouse():
    events = [
        _event("query_timeout", "compute_wh", 40000),
        _event("query_timeout", "compute_wh", 50000),
        _event("query_timeout", "analytics_wh", 45000),
        _event("auth_error", "compute_wh", 200),
    ]
    diagnoses = diagnose(events)
    assert len(diagnoses) == 3
    compute = [d for d in diagnoses if d.warehouse == "compute_wh"
               and d.category == "query performance"][0]
    assert compute.event_count == 2
    assert compute.mean_duration_ms == 45000.0
    assert compute.p95_duration_ms == 50000


def test_diagnose_empty_events():
    assert diagnose([]) == []


def test_diagnose_confidence_high_with_three_events():
    events = [_event("slow_query", "compute_wh", 9000 + i) for i in range(3)]
    (diagnosis,) = diagnose(events)
    assert diagnosis.confidence == "high"
    assert not diagnosis.escalate


def test_diagnose_confidence_medium_with_one_event():
    (diagnosis,) = diagnose([_event("auth_error")])
    assert diagnosis.confidence == "medium"
    assert diagnosis.category == "authentication"
    assert not diagnosis.escalate


def test_diagnose_unknown_escalates_with_low_confidence():
    (diagnosis,) = diagnose([_event("something_new")])
    assert diagnosis.category == "unknown"
    assert diagnosis.confidence == "low"
    assert diagnosis.escalate is True
    assert diagnosis.kb_citations == []


def test_diagnose_five_high_severity_events_escalate():
    events = [_event("query_timeout", "compute_wh", 60000, "high")
              for _ in range(5)]
    (diagnosis,) = diagnose(events)
    assert diagnosis.escalate is True


def test_diagnose_kb_citations_point_at_real_articles():
    (diagnosis,) = diagnose([_event("query_timeout")])
    assert diagnosis.kb_citations
    assert diagnosis.kb_citations[0][0] == "kb-query-timeout"


def test_self_service_plan_numbers_steps_and_cites():
    (diagnosis,) = diagnose([_event("connection_failure")])
    plan = diagnosis.self_service_plan()
    assert [p["step"] for p in plan] == list(range(1, len(plan) + 1))
    assert all(p["kb_article"] == "kb-connection-failure" for p in plan)
    assert "network" in plan[0]["action"].lower()
