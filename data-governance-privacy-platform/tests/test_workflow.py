"""Tests for the privacy-rights workflow runner and ops alerts."""

import pytest

from governance.catalog import Catalog, Column, Dataset
from governance.ops import check_failure, check_sla, collect_alerts, health_summary
from governance.workflow import (
    PrivacyRequest,
    WorkflowRunner,
    fulfill,
    locate_records,
    verify_identity,
)


def _catalog(rows_members=1, held_rows=1):
    catalog = Catalog()
    catalog.register(Dataset(
        name="members", owner_team="test", system="Snowflake",
        retention_days=730, legal_hold=False,
        columns=[Column("subject_id", "string")],
        rows=[{"subject_id": "SUBJ-1"} for _ in range(rows_members)],
    ))
    catalog.register(Dataset(
        name="loans", owner_team="test", system="Snowflake",
        retention_days=1095, legal_hold=True,
        columns=[Column("subject_id", "string")],
        rows=[{"subject_id": "SUBJ-1"} for _ in range(held_rows)],
    ))
    return catalog


def _request(**kw):
    base = {"request_id": "REQ-T1", "subject_id": "SUBJ-1",
            "kind": "erasure", "regulation": "CCPA", "received_day": 0}
    base.update(kw)
    return PrivacyRequest(**base)


def test_sla_deadline_ccpa_45_days():
    assert _request(regulation="CCPA").sla_deadline_day() == 45


def test_sla_deadline_gdpr_30_days():
    assert _request(regulation="GDPR").sla_deadline_day() == 30


def test_days_remaining_counts_from_received_day():
    req = _request(received_day=10, regulation="GDPR")
    assert req.days_remaining(28) == 12


def test_bad_kind_rejected():
    with pytest.raises(ValueError):
        _request(kind="opt-out")


def test_bad_regulation_rejected():
    with pytest.raises(ValueError):
        _request(regulation="GLBA")


def test_verify_identity_known_subject():
    req = _request()
    assert verify_identity(req, {"SUBJ-1", "SUBJ-2"}) is True


def test_verify_identity_unknown_subject():
    req = _request(subject_id="SUBJ-9")
    assert verify_identity(req, {"SUBJ-1"}) is False


def test_locate_records_counts_per_dataset():
    assert locate_records(_catalog(rows_members=2, held_rows=1), "SUBJ-1") == {
        "members": 2, "loans": 1}


def test_locate_records_empty_for_unknown_subject():
    assert locate_records(_catalog(), "SUBJ-9") == {}


def test_erasure_fulfilment_skips_held_dataset():
    catalog = _catalog(rows_members=2, held_rows=1)
    report = fulfill(_request(), catalog)
    assert report["erased_total"] == 2
    assert report["held_datasets"] == ["loans"]
    assert len(catalog.get("members").rows) == 0
    assert len(catalog.get("loans").rows) == 1


def test_access_fulfilment_exports_held_dataset_too():
    catalog = _catalog(rows_members=1, held_rows=1)
    report = fulfill(_request(kind="access"), catalog)
    assert report["records_total"] == 2
    held = [e for e in report["entries"] if e["dataset"] == "loans"][0]
    assert held["held"] is True


def test_run_request_erasure_fulfils():
    catalog = _catalog()
    req = _request()
    runner = WorkflowRunner()
    runner.run_request(req, catalog, {"SUBJ-1"})
    assert req.state == "fulfilled"
    assert req.completed_steps == ["verify_identity", "locate_records", "fulfil"]


def test_run_request_unknown_subject_rejected():
    catalog = _catalog()
    req = _request(subject_id="SUBJ-9")
    runner = WorkflowRunner()
    runner.run_request(req, catalog, {"SUBJ-1"})
    assert req.state == "rejected"
    assert "fulfil" not in req.completed_steps
    assert len(catalog.get("members").rows) == 1  # nothing deleted


def test_idempotent_step_runs_once():
    calls = {"n": 0}

    def counting():
        calls["n"] += 1
        return "done"

    req = _request()
    runner = WorkflowRunner()
    assert runner.run_step(req, "step_a", counting) == "done"
    assert runner.run_step(req, "step_a", counting) == "done"
    assert calls["n"] == 1


def test_retry_succeeds_on_third_attempt():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient")
        return "ok"

    req = _request()
    runner = WorkflowRunner(max_attempts=3)
    assert runner.run_step(req, "flaky", flaky) == "ok"
    assert runner.attempts_for(req, "flaky") == 3


def test_step_failure_after_retries_marks_request_failed():
    def always_fails():
        raise RuntimeError("downstream down")

    catalog = _catalog()
    req = _request()
    runner = WorkflowRunner(max_attempts=2)
    # Fail the fulfil step by making the catalog unusable mid-run:
    # simplest is a runner whose fulfil step always raises.
    orig_fulfill = fulfill
    try:
        import governance.workflow as wf
        wf.fulfill = lambda *a: always_fails()  # noqa: E731
        runner.run_request(req, catalog, {"SUBJ-1"})
    finally:
        import governance.workflow as wf
        wf.fulfill = orig_fulfill
    assert req.state == "failed"
    assert runner.attempts_for(req, "fulfil") == 2


def test_sla_alert_critical_when_overdue():
    req = _request(regulation="GDPR", received_day=0)
    alerts = check_sla(req, today_day=31)
    assert len(alerts) == 1 and alerts[0].severity == "critical"
    assert alerts[0].rule == "sla-breach"


def test_sla_alert_warning_within_five_days():
    req = _request(regulation="GDPR", received_day=0)
    alerts = check_sla(req, today_day=28)
    assert len(alerts) == 1 and alerts[0].severity == "warning"


def test_sla_alert_none_for_fulfilled_request():
    req = _request(regulation="GDPR", received_day=0, state="fulfilled")
    assert check_sla(req, today_day=99) == []


def test_failure_alerts():
    assert check_failure(_request(state="failed"))[0].severity == "critical"
    assert check_failure(_request(state="rejected"))[0].severity == "warning"
    assert check_failure(_request(state="fulfilled")) == []


def test_collect_alerts_critical_first():
    reqs = [_request(request_id="R1", regulation="GDPR", received_day=0, state="failed"),
            _request(request_id="R2", regulation="GDPR", received_day=0)]
    alerts = collect_alerts(reqs, today_day=28)
    assert alerts[0].severity == "critical"
    assert len(alerts) == 3  # R1: sla-breach + request-failed; R2: sla-at-risk


def test_health_summary_counts():
    reqs = [_request(request_id="R1", state="fulfilled"),
            _request(request_id="R2", state="failed"),
            _request(request_id="R3", regulation="GDPR", received_day=0)]
    summary = health_summary(reqs, today_day=31)
    assert summary["total_requests"] == 3
    assert summary["by_state"] == {"fulfilled": 1, "failed": 1, "received": 1}
    assert summary["overdue"] == 1
    assert summary["alerts_critical"] == 2
