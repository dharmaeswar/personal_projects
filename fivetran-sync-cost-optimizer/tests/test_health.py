from datetime import datetime, timedelta

import pytest

from sync_cost.health import SyncHealth, SyncRun

NOW = datetime(2026, 12, 4, 12, 0, 0)


def run(connector="crm", table="accounts", start=NOW - timedelta(hours=2),
        minutes=5, status="succeeded", rows=100, error=None):
    return SyncRun(connector=connector, table=table, started_at=start,
                   finished_at=start + timedelta(minutes=minutes),
                   status=status, rows_synced=rows, error=error)


def test_record_rejects_unknown_status():
    health = SyncHealth()
    with pytest.raises(ValueError, match="unknown status"):
        health.record(run(status="weird"))


def test_record_rejects_finished_before_started():
    health = SyncHealth()
    bad = run()
    bad.finished_at = bad.started_at - timedelta(minutes=1)
    with pytest.raises(ValueError, match="before started"):
        health.record(bad)


def test_record_rejects_failed_run_without_error():
    health = SyncHealth()
    with pytest.raises(ValueError, match="no error message"):
        health.record(run(status="failed", rows=0))


def test_failure_rate_counts_failed_over_total():
    health = SyncHealth()
    health.record(run())
    health.record(run(start=NOW - timedelta(hours=1), status="failed",
                      rows=0, error="timeout"))
    assert health.failure_rate("crm", "accounts") == 0.5
    assert health.failure_rate("crm", "missing") == 0.0


def test_last_successful_sync_ignores_failures():
    health = SyncHealth()
    good = NOW - timedelta(hours=5)
    health.record(run(start=good))
    health.record(run(start=NOW - timedelta(hours=1), status="failed",
                      rows=0, error="timeout"))
    assert health.last_successful_sync("crm", "accounts") == \
        good + timedelta(minutes=5)


def test_staleness_is_minutes_since_last_good_sync():
    health = SyncHealth()
    health.record(run(start=NOW - timedelta(hours=3)))
    assert health.staleness_minutes("crm", "accounts", NOW) == 175


def test_staleness_is_none_when_never_synced():
    assert SyncHealth().staleness_minutes("crm", "accounts", NOW) is None


def test_sla_breach_for_stale_and_never_synced_tables():
    health = SyncHealth()
    health.record(run(start=NOW - timedelta(hours=3)))
    health.record(run(connector="crm", table="fresh",
                      start=NOW - timedelta(minutes=10)))
    breaches = health.sla_breaches(
        {("crm", "accounts"): 60, ("crm", "fresh"): 60,
         ("crm", "never"): 60}, NOW)
    assert [b["table"] for b in breaches] == ["accounts"]
    assert breaches[0]["staleness_minutes"] == 175


def test_summary_counts_by_status():
    health = SyncHealth()
    health.record(run())
    health.record(run(start=NOW - timedelta(hours=1), status="failed",
                      rows=0, error="timeout"))
    health.record(run(start=NOW - timedelta(minutes=30),
                      status="cancelled", rows=0))
    assert health.summary() == {
        "total_runs": 3, "succeeded": 1, "failed": 1, "cancelled": 1,
        "failure_rate": 0.333,
    }


def test_failed_runs_filter():
    health = SyncHealth()
    health.record(run())
    health.record(run(start=NOW - timedelta(hours=1), status="failed",
                      rows=0, error="timeout"))
    assert len(health.failed_runs()) == 1
    assert health.failed_runs("other") == []
