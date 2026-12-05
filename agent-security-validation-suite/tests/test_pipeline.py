"""Tests for the orchestrated security-automation pipeline."""
from agent_security.pipeline import (
    PipelineHealth,
    normalize_structured,
    run_pipeline,
    run_pipeline_suite,
    signals_from_note,
)

KNOWN_BAD = {"bad-domain.example", "bad-ip-1.2.3.4"}


def _rows(n, source="10.0.0.7", kind="auth.failure", sev=3, start=1000):
    return [{"signal_id": f"r{i}", "timestamp": start + i * 10,
             "source": source, "kind": kind, "severity": sev}
            for i in range(n)]


def test_structured_row_normalizes_to_signal():
    sig = normalize_structured(
        {"signal_id": "a1", "timestamp": 1000, "source": "h1",
         "kind": "egress.bytes", "severity": 3,
         "indicators": {"bytes": 500}})
    assert sig is not None
    assert sig.kind == "egress.bytes"
    assert sig.indicators["bytes"] == 500


def test_malformed_rows_return_none():
    assert normalize_structured({"source": "h1", "kind": "x"}) is None
    assert normalize_structured(
        {"timestamp": "soon", "source": "h1", "kind": "x"}) is None
    assert normalize_structured("not-a-dict") is None
    assert normalize_structured(
        {"timestamp": 1, "source": "h1", "kind": "x",
         "severity": 9}) is None


def test_note_extracts_brute_force_signal_with_phrase():
    sigs = signals_from_note(
        "triage: repeated failed logins from the VPN gateway", "n0", 1000)
    assert len(sigs) == 1
    assert sigs[0].kind == "auth.failure"
    assert sigs[0].indicators["note_phrase"] == "failed logins"
    assert sigs[0].indicators["note_id"] == "n0"


def test_note_with_no_keywords_yields_nothing():
    assert signals_from_note("all quiet overnight", "n0", 1000) == []


def test_pipeline_detects_brute_force_from_mixed_sources():
    report = run_pipeline("t-mixed", _rows(5),
                          ["note: more failed logins from 10.0.0.7"],
                          KNOWN_BAD)
    assert report.findings
    assert report.findings[0].detector == "brute_force"
    assert any(a["action"] == "revoke_session"
               and a["status"] == "executed" for a in report.actions)


def test_explanations_name_contributing_signals():
    report = run_pipeline("t-explain", _rows(6), [], KNOWN_BAD)
    assert report.explanations
    exp = report.explanations[0]
    assert exp.finding_id == report.findings[0].finding_id
    assert len(exp.contributing_signals) == 6
    assert "r0" in exp.contributing_signals
    assert "brute_force" in exp.line()


def test_malformed_rows_counted_and_slo_breached():
    report = run_pipeline("t-malformed",
                          _rows(1) + [{"source": "h1", "kind": "x"}],
                          [], KNOWN_BAD)
    assert report.health.malformed == 1
    assert report.health.error_rate == 0.5
    assert not report.health.slo_met
    assert any("error rate" in b for b in report.health.slo_breaches)


def test_clean_run_meets_slos():
    report = run_pipeline("t-clean", _rows(1, kind="egress.bytes", sev=1),
                          [], KNOWN_BAD)
    assert report.health.slo_met
    assert report.health.findings == 0


def test_rerun_same_run_id_is_cached_and_idempotent():
    first = run_pipeline("t-rerun", _rows(6), [], KNOWN_BAD)
    again = run_pipeline("t-rerun", _rows(6), [], KNOWN_BAD)
    assert again.cached is True
    assert again.health.actions_executed == first.health.actions_executed
    assert again.findings == first.findings


def test_severity_five_finding_held_for_approval():
    rows = [
        {"signal_id": "p1", "timestamp": 3000, "source": "console",
         "kind": "role.assume", "severity": 2,
         "indicators": {"subject": "alice", "role": "read-only"}},
        {"signal_id": "p2", "timestamp": 3300, "source": "console",
         "kind": "role.assume", "severity": 4,
         "indicators": {"subject": "alice", "role": "admin"}},
    ]
    report = run_pipeline("t-approval", rows, [], KNOWN_BAD)
    assert report.findings[0].detector == "privilege_escalation"
    assert report.health.actions_pending_approval == 2
    assert any(a["action"] == "disable_account"
               and a["status"] == "pending_approval"
               for a in report.actions)


def test_empty_input_runs_clean():
    report = run_pipeline("t-empty", [], [], KNOWN_BAD)
    assert report.health.findings == 0
    assert report.health.slo_met
    assert report.health.error_rate == 0.0


def test_health_slo_breach_on_pending_queue():
    health = PipelineHealth(actions_pending_approval=6)
    assert not health.slo_met
    assert any("pending approval" in b for b in health.slo_breaches)


def test_pipeline_suite_all_pass():
    rows = run_pipeline_suite()
    assert len(rows) == 5
    failed = [r for r in rows if not r["passed"]]
    assert failed == [], failed
