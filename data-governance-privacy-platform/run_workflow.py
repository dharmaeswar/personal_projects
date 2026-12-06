"""End-to-end privacy-rights workflow demo (SoFi Privacy Engineering).

Seeds a small catalog (members on Snowflake, loan_applications on
Snowflake under legal hold, support_tickets on Postgres), then runs
four CCPA / GDPR requests through the workflow runner:

- REQ-001: CCPA erasure for SUBJ-1007 — fulfilled; held data kept.
- REQ-002: GDPR access for SUBJ-1007 — fulfilled via export.
- REQ-003: CCPA erasure for an unknown subject — identity fails, rejected.
- REQ-004: GDPR erasure for SUBJ-1007, received day 0 and still open
  on day 28 — SLA warning (2 days left), left unfulfilled on purpose
  so the alert rule fires.

Also demonstrates a flaky step (fails twice, succeeds on the third
attempt) and idempotency (re-running REQ-001's verify step returns the
stored result without re-executing). Writes ``workflow_report.txt``
and ``workflow_report.json`` next to this file.

All data is synthetic and seeded in this file. Nothing here touches a
real Snowflake, Postgres, or S3 system.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance.catalog import Catalog, Column, Dataset  # noqa: E402
from governance.ops import collect_alerts, health_summary  # noqa: E402
from governance.workflow import PrivacyRequest, WorkflowRunner  # noqa: E402

SUBJECT = "SUBJ-1007"
TODAY_DAY = 28


def seed_catalog() -> Catalog:
    """Synthetic catalog: one held dataset, two open ones. Every person is invented."""
    catalog = Catalog()
    catalog.register(Dataset(
        name="members", owner_team="member-platform", system="Snowflake",
        retention_days=730, legal_hold=False,
        columns=[Column("subject_id", "string"), Column("member_id", "string"),
                 Column("email", "string")],
        rows=[{"subject_id": SUBJECT, "member_id": "M-1007", "email": "a@example.com"},
              {"subject_id": "SUBJ-2001", "member_id": "M-2001", "email": "b@example.com"}],
    ))
    catalog.register(Dataset(
        name="loan_applications", owner_team="lending", system="Snowflake",
        retention_days=1095, legal_hold=True,
        columns=[Column("subject_id", "string"), Column("application_id", "string"),
                 Column("credit_score", "string")],
        rows=[{"subject_id": SUBJECT, "application_id": "LA-77", "credit_score": "720"}],
    ))
    catalog.register(Dataset(
        name="support_tickets", owner_team="support", system="Postgres",
        retention_days=365, legal_hold=False,
        columns=[Column("subject_id", "string"), Column("ticket_id", "string")],
        rows=[{"subject_id": SUBJECT, "ticket_id": "T-501"}],
    ))
    return catalog


def _flaky_step_factory():
    """A step that fails twice, then succeeds — the retry path, exercised."""
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError(f"transient downstream error (attempt {calls['n']})")
        return {"recovered": True, "attempts": calls["n"]}

    return flaky, calls


def main() -> dict:
    catalog = seed_catalog()
    known_subjects = {row["subject_id"] for ds in catalog.all() for row in ds.rows}
    runner = WorkflowRunner(max_attempts=3)

    req1 = PrivacyRequest("REQ-001", SUBJECT, "erasure", "CCPA", received_day=0)
    req2 = PrivacyRequest("REQ-002", SUBJECT, "access", "GDPR", received_day=0)
    req3 = PrivacyRequest("REQ-003", "SUBJ-9999", "erasure", "CCPA", received_day=5)
    req4 = PrivacyRequest("REQ-004", SUBJECT, "erasure", "GDPR", received_day=0)
    requests = [req1, req2, req3, req4]

    res1 = runner.run_request(req1, catalog, known_subjects)
    res2 = runner.run_request(req2, catalog, known_subjects)
    res3 = runner.run_request(req3, catalog, known_subjects)
    # REQ-004 is left open on purpose: it drives the SLA warning alert.
    _ = req4

    # Idempotency: re-running REQ-001's verify step returns the stored
    # result without executing the check again.
    from governance.workflow import verify_identity  # noqa: E402
    cached = runner.run_step(req1, "verify_identity",
                             verify_identity, req1, known_subjects)
    assert cached is True

    # Retry: a flaky step fails twice, then succeeds on attempt 3.
    flaky, calls = _flaky_step_factory()
    flaky_result = runner.run_step(req1, "flaky_downstream_call", flaky)

    summary = health_summary(requests, TODAY_DAY)
    alerts = collect_alerts(requests, TODAY_DAY)

    report = {
        "today_day": TODAY_DAY,
        "requests": [
            {"request_id": r.request_id, "subject_id": r.subject_id,
             "kind": r.kind, "regulation": r.regulation,
             "received_day": r.received_day,
             "sla_deadline_day": r.sla_deadline_day(),
             "days_remaining": r.days_remaining(TODAY_DAY),
             "state": r.state, "completed_steps": r.completed_steps,
             "audit_trail": r.audit_trail}
            for r in requests
        ],
        "erasure_req001": res1.get("fulfilment"),
        "access_req002_records": (
            sum(e["records_found"] for e in res2["fulfilment"]["entries"])
            if "fulfilment" in res2 else 0),
        "rejected_req003_state": req3.state,
        "flaky_step": {"result": flaky_result, "attempts": calls["n"]},
        "health": summary,
    }

    root = Path(__file__).resolve().parent
    (root / "workflow_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    lines = [
        "Privacy-rights workflow report",
        f"today: day {TODAY_DAY}",
        "",
        "Requests:",
    ]
    for r in requests:
        lines.append(
            f"  {r.request_id} {r.regulation} {r.kind} subject {r.subject_id}: "
            f"{r.state} (deadline day {r.sla_deadline_day()}, "
            f"{r.days_remaining(TODAY_DAY)} day(s) left)")
    lines += [
        "",
        f"REQ-001 erasure: {res1['fulfilment']['erased_total']} record(s) erased, "
        f"held in {res1['fulfilment']['held_datasets']}",
        f"REQ-002 access export: {report['access_req002_records']} record(s) exported",
        f"REQ-003: {req3.state} (unknown subject, identity not verified)",
        f"Flaky step: recovered on attempt {calls['n']} of 3",
        "",
        f"Health: {summary['total_requests']} requests, "
        f"{summary['alerts_total']} alert(s) "
        f"({summary['alerts_critical']} critical, {summary['alerts_warning']} warning)",
    ]
    for alert in alerts:
        lines.append(f"  [{alert.severity}] {alert.rule}: {alert.message}")
    (root / "workflow_report.txt").write_text("\n".join(lines) + "\n")

    print("Privacy workflow demo complete.")
    print(f"  REQ-001 erasure: {res1['fulfilment']['erased_total']} erased, "
          f"held in {res1['fulfilment']['held_datasets']}")
    print(f"  REQ-002 access: {report['access_req002_records']} record(s) exported")
    print(f"  REQ-003: {req3.state}")
    print(f"  Flaky step recovered on attempt {calls['n']} of 3")
    print(f"  Health: {summary['alerts_total']} alert(s) "
          f"({summary['alerts_critical']} critical, {summary['alerts_warning']} warning)")
    print("  reports written: workflow_report.txt, workflow_report.json")
    return report


if __name__ == "__main__":
    main()
