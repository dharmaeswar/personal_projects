from datetime import date

from data_platform_operations.component_job import (
    mask_sensitive,
    run_component_job,
    scan_for_secrets,
    triage_alert,
)

RUN = date(2026, 12, 10)


def _rec(rid, **kw):
    base = {"id": rid, "region": "us-west", "amount": 10.0,
            "event_date": date(2026, 12, 9), "updated_at": "2026-12-09T01:00"}
    base.update(kw)
    return base


def _run(records):
    return run_component_job(records, required_fields=["id", "region", "amount"],
                             retention_days=90, run_date=RUN)


def test_partitions_by_region_and_control_total():
    r = _run([_rec("1"), _rec("2", region="eu", amount=5.5)])
    assert r.row_count == 2
    assert set(r.partitions) == {"us-west", "eu"}
    assert r.control_total() == 15.5


def test_dedupe_keeps_latest_copy():
    r = _run([_rec("1", amount=10.0), _rec("1", amount=12.0, updated_at="2026-12-09T02:00")])
    assert r.duplicates_removed == 1
    assert r.control_total() == 12.0


def test_missing_required_field_quarantined_with_reason():
    r = _run([_rec("1", region="")])
    assert r.row_count == 0
    assert r.quarantined[0]["_reason"] == "missing region"


def test_retention_window_drops_expired_rows():
    r = _run([_rec("1", event_date=date(2026, 1, 1)), _rec("2")])
    assert r.expired_dropped == 1
    assert r.row_count == 1


def test_sensitive_values_masked_before_write():
    r = _run([_rec("1", note="card 4111 1111 1111 1111 mail a.b@example.com")])
    note = r.partitions["us-west"][0]["note"]
    assert "4111" not in note and note.count("*") >= 12
    assert "a.b@" not in note and "***@example.com" in note


def test_mask_sensitive_keeps_last_four():
    assert mask_sensitive("4111111111111111").endswith("1111")


def test_rerun_is_idempotent():
    batch = [_rec("1"), _rec("2")]
    assert _run(batch + batch).row_count == 2


def test_scan_for_secrets_names_only():
    found = scan_for_secrets("password = 'hunter2'\nkey AKIAIOSFODNN7EXAMPLE")
    assert "hardcoded_password" in found and "aws_access_key" in found
    assert all("hunter2" not in f for f in found)


def test_scan_clean_text():
    assert scan_for_secrets("import os\nprint(os.environ['X'])") == []


def test_triage_basic_fixable():
    assert triage_alert("stale_extract") == "fix_basic"


def test_triage_security_always_escalates():
    assert triage_alert("security_incident") == "escalate"


def test_triage_repeating_basic_escalates_and_unknown_escalates():
    assert triage_alert("late_arrival", repeat_count=3) == "escalate"
    assert triage_alert("mystery_failure") == "escalate"
