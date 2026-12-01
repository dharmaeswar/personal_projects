"""Tests for normalization/quarantine, response safety, investigation
queries, the full pipeline, and adversary-emulation coverage."""
import json
import sqlite3

from detection_engine import emulation, investigate, normalize, respond, rules, telemetry
from detection_engine.pipeline import run

T0 = 1_700_000_000


def fresh_conn():
    conn = sqlite3.connect(":memory:")
    normalize.init_db(conn)
    return conn


def raw_event(eid="x1", ts=T0, source="identity", actor="u1", action="login",
              outcome="success", **extra):
    d = {"event_id": eid, "ts": ts, "source": source, "actor": actor,
         "asset": "idp", "action": action, "outcome": outcome,
         "ip": "10.0.0.1", "country": "US", "asn": "AS12345", "details": {}}
    d.update(extra)
    return d


# --- normalize ---

def test_normalize_accepts_valid_and_quarantines_bad_rows():
    conn = fresh_conn()
    counts = normalize.load_events(conn, [
        raw_event("ok-1"),
        raw_event("bad-1", ts="not-a-time"),
        {"event_id": "bad-2", "ts": T0},  # missing source/actor/action/outcome
        raw_event("bad-3", source="carrier-pigeon"),
        raw_event("ok-1"),  # duplicate
    ])
    assert counts == {"stored": 1, "quarantined": 3, "duplicates": 1}
    rows = normalize.fetch_events(conn)
    assert [r["event_id"] for r in rows] == ["ok-1"]
    reasons = [r[1] for r in conn.execute("SELECT event_id, reason FROM quarantine")]
    assert any("ts is not an integer" in r for r in reasons)
    assert any("duplicate event_id" in r for r in reasons)


def test_telemetry_dataset_is_deterministic():
    first = telemetry.generate_all(seed=7)
    second = telemetry.generate_all(seed=7)
    assert [e["event_id"] for e in first] == [e["event_id"] for e in second]
    assert len(first) == 48  # 35 identity + 5 cloud + 4 endpoint + 4 build


# --- respond ---

def _finding(rule_id="R-003", severity="critical", actor="mallory"):
    return {"finding_id": "f-1", "rule_id": rule_id, "severity": severity,
            "actor": actor, "asset": "aws:iam", "ts": T0, "summary": "test"}


def test_auto_action_executes_and_is_idempotent():
    conn = fresh_conn()
    first = respond.execute(conn, _finding(), "revoke_credential")
    assert first["status"] == "executed" and first["repeated"] is False
    second = respond.execute(conn, _finding(), "revoke_credential")
    assert second["status"] == "executed" and second["repeated"] is True
    assert second["action_id"] == first["action_id"]
    rows = conn.execute("SELECT COUNT(*) FROM actions").fetchone()[0]
    assert rows == 1


def test_destructive_action_held_without_approval_then_executes():
    conn = fresh_conn()
    held = respond.execute(conn, _finding(), "isolate_host")
    assert held["status"] == "held_for_approval"
    # Held record is idempotent too: a second call returns the held record.
    again = respond.execute(conn, _finding(), "isolate_host")
    assert again["status"] == "held_for_approval" and again["repeated"] is True
    # A different finding can be executed with approval.
    approved = respond.execute(conn, _finding(), "isolate_host", approved=True)
    assert approved["status"] == "held_for_approval"  # same finding id -> held record
    other = dict(_finding(), finding_id="f-2")
    ok = respond.execute(conn, other, "isolate_host", approved=True)
    assert ok["status"] == "executed"


def test_unknown_action_rejected():
    conn = fresh_conn()
    try:
        respond.execute(conn, _finding(), "wipe_disk")
    except ValueError as e:
        assert "unknown action" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_auto_respond_playbook_holds_destructive_actions():
    conn = fresh_conn()
    actions = respond.auto_respond(conn, _finding(rule_id="R-003"))
    by_type = {a["action_type"]: a["status"] for a in actions}
    assert by_type["revoke_credential"] == "executed"
    assert by_type["disable_account"] == "held_for_approval"
    low = respond.auto_respond(conn, _finding(rule_id="R-004", severity="medium"))
    assert low == []


# --- investigate ---

def _loaded_conn():
    conn = fresh_conn()
    normalize.load_events(conn, telemetry.generate_all())
    return conn


def test_failed_logins_by_ip_groups_correctly():
    conn = _loaded_conn()
    rows = investigate.failed_logins_by_ip(conn)
    assert rows[0]["ip"] == "198.51.100.77" and rows[0]["failures"] == 6


def test_events_by_actor_and_timeline():
    conn = _loaded_conn()
    rows = investigate.events_by_actor(conn, "alice.chen")
    assert len(rows) == 14  # 6 baseline logins + 6 burst failures + 1 cloud + 1 endpoint
    assert all(r["actor"] == "alice.chen" for r in rows)
    finding = {"actor": "carol.diaz", "ts": telemetry.BASE_TS + 61_200}
    timeline = investigate.timeline_for_finding(conn, finding, before_s=3600, after_s=60)
    assert any(r["event_id"] == "idn-travel-2" for r in timeline)
    assert any(r["event_id"] == "idn-travel-1" for r in timeline)


# --- emulation ---

def test_emulation_scenarios_all_pass():
    results = emulation.run_all()
    assert len(results) == 4
    for r in results:
        assert r["passed"], f"scenario {r['scenario']} failed: {r}"


def test_full_dataset_fires_every_rule():
    coverage = emulation.validate_full_dataset()
    assert coverage["rules_with_no_finding"] == []
    assert coverage["findings"] == 8
    assert coverage["by_rule"] == {"R-001": 1, "R-002": 1, "R-003": 1,
                                   "R-004": 2, "R-005": 1, "R-006": 1,
                                   "R-007": 1}


# --- full pipeline run ---

def test_pipeline_run_writes_report_and_db(tmp_path, monkeypatch):
    import detection_engine.pipeline as pipe
    monkeypatch.setattr(pipe, "DB_PATH", tmp_path / "detection_results.db")
    monkeypatch.setattr(pipe, "REPORT_PATH", tmp_path / "detection_report.json")
    report = run()
    assert report["events_generated"] == 48
    assert report["events_stored"] == 48
    assert report["events_quarantined"] == 0
    assert report["findings"] == 8
    assert report["emulation_all_passed"] is True
    executed = [a for a in report["actions"] if a["status"] == "executed"]
    held = [a for a in report["actions"] if a["status"] == "held_for_approval"]
    assert len(executed) == 9  # revoke x8 + block x2 (R-001, R-002, R-005) minus... see count: R-001 2, R-002 2, R-003 1, R-005 2, R-006 1, R-007 1 = 9
    assert len(held) == 3       # disable_account x2 (R-003, R-007) + isolate_host x1 (R-006)
    data = json.loads((tmp_path / "detection_report.json").read_text())
    assert data["findings"] == 8
    conn = sqlite3.connect(tmp_path / "detection_results.db")
    assert conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0] == 8
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 48
