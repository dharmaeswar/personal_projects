"""Tests for multi-tier application-support RCA (synthetic logs)."""
import pytest

from observability.app_support_rca import (TierLog, ai_rca_draft,
                                           correlate_by_trace,
                                           first_error_minute,
                                           generate_synthetic_incident,
                                           rank_root_causes,
                                           ticket_draft,
                                           tier_error_rates)

LOGS = generate_synthetic_incident(seed=42, minutes=240,
                                   db_failure_start=100)


def test_db_tier_fails_first_then_api_then_web():
    assert first_error_minute(LOGS, "db", since=100) == 100
    assert first_error_minute(LOGS, "api", since=100) >= 103
    assert first_error_minute(LOGS, "web", since=100) >= 105


def test_tier_error_rates_baseline_vs_incident():
    baseline = tier_error_rates(LOGS, 40, 99)
    incident = tier_error_rates(LOGS, 100, 239)
    assert all(rate < 0.05 for rate in baseline.values())
    assert incident["db"] > 0.6
    assert incident["api"] > 0.4
    assert incident["web"] > 0.3
    assert tier_error_rates([], 0, 10) == {"web": 0.0, "api": 0.0,
                                           "db": 0.0}


def test_ranking_puts_db_first_not_loudest_web_tier():
    ranked = rank_root_causes(LOGS, incident_start=100)
    assert ranked[0]["tier"] == "db"
    assert ranked[0]["error_lift"] > 0.6
    assert any("downstream" in e and "api" in e
               for e in ranked[0]["evidence"])
    assert ranked[0]["score"] > ranked[1]["score"] > ranked[2]["score"] \
        or ranked[1]["score"] >= ranked[2]["score"]


def test_ai_draft_high_confidence_and_human_gate():
    draft = ai_rca_draft(LOGS, incident_start=100)
    assert draft.suspected_tier == "db"
    assert draft.confidence == "high"
    assert draft.status == "draft"
    assert any("connection-pool" in c
               for c in draft.recommended_checks)
    with pytest.raises(ValueError):
        ticket_draft(draft)          # unapproved draft cannot file
    with pytest.raises(ValueError):
        draft.approve("")            # reviewer must be named
    draft.approve("support-lead")
    ticket = ticket_draft(draft)
    assert ticket["priority"] == "2 - High"
    assert ticket["state"] == "draft - not filed"
    assert "support-lead" in ticket["work_notes"]


def test_correlate_by_trace_links_tiers():
    traces = correlate_by_trace(LOGS)
    assert traces
    sample = next(iter(traces.values()))
    assert {r.tier for r in sample} == {"web", "api", "db"}


def test_healthy_window_gives_low_confidence():
    healthy = [TierLog(m, tier, f"{tier}-svc", "INFO", "ok")
               for m in range(120) for tier in ("web", "api", "db")]
    draft = ai_rca_draft(healthy, incident_start=60)
    assert draft.confidence == "low"
    assert all(c["error_lift"] == 0.0
               for c in rank_root_causes(healthy, 60))


def test_generation_is_deterministic():
    again = generate_synthetic_incident(seed=42, minutes=240,
                                        db_failure_start=100)
    assert again == LOGS
