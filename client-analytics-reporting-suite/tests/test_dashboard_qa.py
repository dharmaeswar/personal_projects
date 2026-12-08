"""Tests for client_analytics.dashboard_qa."""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from client_analytics import dashboard_qa


def _monthly():
    return [
        {"month": "2026-05", "txn_count": 10, "volume": 1000.00,
         "avg_ticket": 100.00, "active_accounts": 8, "volume_change_pct": None},
        {"month": "2026-06", "txn_count": 20, "volume": 2200.00,
         "avg_ticket": 110.00, "active_accounts": 12, "volume_change_pct": 120.00},
    ]


def _channels():
    return [
        {"channel": "online", "txn_count": 18, "volume": 1920.00, "avg_ticket": 106.67},
        {"channel": "branch", "txn_count": 12, "volume": 1280.00, "avg_ticket": 106.67},
    ]


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE transactions (month TEXT, channel TEXT, amount REAL)")
    conn.executemany(
        "INSERT INTO transactions VALUES (?, ?, ?)",
        [("2026-05", "online", 100.0), ("2026-06", "branch", 200.0)])
    conn.row_factory = sqlite3.Row
    return conn


def test_spec_covers_every_dashboard_kpi():
    assert len(dashboard_qa.DASHBOARD_SPEC) == 6
    for row in dashboard_qa.DASHBOARD_SPEC:
        for field in dashboard_qa.SPEC_FIELDS:
            assert row[field], f"missing {field} in {row}"
    names = [r["kpi"] for r in dashboard_qa.DASHBOARD_SPEC]
    assert "Total Volume" in names and "MoM Volume Change %" in names


def test_consistent_kpis_pass():
    assert dashboard_qa.check_kpi_consistency(_monthly(), _channels()) == []


def test_total_mismatch_is_flagged():
    bad = _channels()
    bad[0] = dict(bad[0], volume=9999.00)
    issues = dashboard_qa.check_kpi_consistency(_monthly(), bad)
    assert any("channel total volume" in i for i in issues)


def test_txn_count_mismatch_is_flagged():
    bad = _channels()
    bad[0] = dict(bad[0], txn_count=99)
    issues = dashboard_qa.check_kpi_consistency(_monthly(), bad)
    assert any("txn count" in i for i in issues)


def test_wrong_avg_ticket_is_flagged():
    bad = _monthly()
    bad[1] = dict(bad[1], avg_ticket=999.00)
    issues = dashboard_qa.check_kpi_consistency(bad, _channels())
    assert any("avg ticket mismatch" in i for i in issues)


def test_wrong_mom_is_flagged():
    bad = _monthly()
    bad[1] = dict(bad[1], volume_change_pct=5.00)
    issues = dashboard_qa.check_kpi_consistency(bad, _channels())
    assert any("MoM change mismatch" in i for i in issues)


def test_empty_tables_are_flagged():
    assert dashboard_qa.check_kpi_consistency([], _channels())


def test_time_query_returns_rows_and_seconds():
    rows, seconds = dashboard_qa.time_query(_conn(), dashboard_qa.MONTHLY_VOLUME_SQL)
    assert len(rows) == 2
    assert seconds >= 0


def test_run_qa_passes_on_good_data_and_writes_report(tmp_path):
    report = dashboard_qa.run_qa(_conn(), _monthly(), _channels())
    assert report["checks_passed"] is True
    assert report["issues"] == []
    assert len(report["query_timings"]) == 2
    assert all(t["seconds"] >= 0 for t in report["query_timings"])
    path = dashboard_qa.write_qa_report(str(tmp_path / "qa.txt"), report)
    text = open(path).read()
    assert "Checks passed: YES" in text
    spec_path = dashboard_qa.write_spec_csv(str(tmp_path / "spec.csv"), )
    assert "Total Volume" in open(spec_path).read()
