import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from iam_platform.audit import decision_counts, events_by_actor, init_db, log_event
from iam_platform.jit import JITStore
from iam_platform.org import Organization
from iam_platform.report import access_drift_report, least_privilege_report

NOW = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)


def _org():
    with open(os.path.join(os.path.dirname(__file__), "..", "accounts.json")) as f:
        return Organization.from_dict(json.load(f))


def test_audit_log_round_trip(tmp_path):
    conn = init_db(str(tmp_path / "audit.db"))
    log_event(conn, NOW.isoformat(), "eng-ana", "s3:GetObject",
              "arn:aws:s3:::app-data/x", "ALLOWED", "JIT grant jit-0001")
    log_event(conn, NOW.isoformat(), "eng-ben", "iam:CreateUser",
              "*", "DENIED", "explicit deny in SCP")
    assert decision_counts(conn) == {"ALLOWED": 1, "DENIED": 1}
    events = events_by_actor(conn, "eng-ana")
    assert len(events) == 1
    assert events[0]["action"] == "s3:GetObject"
    assert events_by_actor(conn, "nobody") == []


def test_least_privilege_report_rows():
    org = _org()
    granted = {"100000000002": ["s3:GetObject", "s3:ListBucket", "ec2:DescribeInstances"],
               "100000000003": ["ecs:UpdateService", "ecr:PushImage"]}
    used = {"100000000002": ["s3:GetObject"],
            "100000000003": ["ecs:UpdateService", "ecr:PushImage"]}
    rows = {r["account"]: r for r in least_privilege_report(org, granted, used)}
    assert rows["prod-comms"]["score"] == 33.3
    assert rows["prod-comms"]["unused"] == ["ec2:DescribeInstances", "s3:ListBucket"]
    assert rows["dev-comms"]["score"] == 100.0
    assert rows["security-audit"]["granted"] == 0


def test_drift_report_sweeps_expired_and_flags_gaps(tmp_path):
    org = _org()
    jit = JITStore()
    req = jit.request_access("eng-ana", "arn:aws:iam::100000000002:role/ProdReadOnly",
                             "100000000002", ["s3:GetObject"], 60, "debug", now=NOW)
    jit.approve(req.request_id, "mgr-cara", now=NOW)
    conn = init_db(str(tmp_path / "audit.db"))
    log_event(conn, NOW.isoformat(), "eng-ana", "s3:GetObject", "*", "ALLOWED", "JIT")
    later = NOW + timedelta(minutes=61)
    drift = access_drift_report(org, jit, conn, later)
    assert drift["expired_grants_swept"] == [req.request_id]
    assert drift["guardrail_gaps"] == [("prod-comms", ["guardduty-enabled"])]
    assert drift["standing_access_grants"] == 0
    assert drift["audit_decision_counts"] == {"ALLOWED": 1}
    assert drift["active_jit_grants"] == 0
