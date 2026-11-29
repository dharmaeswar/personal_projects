"""Tests for the audiobook listening ETL pipeline.

Run with: python3 -m unittest discover -s tests -v
Sample data (data/*.json) is synthetic and seeded; the counts below are
computed from that fixture, not from any real platform.
"""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from listening_etl import pipeline, reporting

ROOT = Path(__file__).resolve().parent.parent


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        raw_events = pipeline.load_json(ROOT / "data" / "listening_events.json")
        raw_titles = pipeline.load_json(ROOT / "data" / "titles.json")
        raw_members = pipeline.load_json(ROOT / "data" / "members.json")
        self.events, self.event_q = pipeline.ingest_events(raw_events)
        self.titles, self.title_q = pipeline.ingest_titles(raw_titles)
        self.members, self.member_q = pipeline.ingest_members(raw_members)
        self.sessions = pipeline.sessionize(self.events)
        self.db_path = self.tmp_path / "warehouse.db"
        self.conn = pipeline.build_warehouse(
            self.db_path, self.sessions, self.titles, self.members
        )

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_ingest_quarantines_bad_events(self):
        # 28 raw rows: 1 duplicate event_id, 1 negative position, 1 bad type.
        self.assertEqual(len(self.events), 25)
        self.assertEqual(len(self.event_q), 3)
        reasons = " | ".join(b.reason for b in self.event_q.breaks)
        self.assertIn("duplicate event_id: E001", reasons)
        self.assertIn("position_seconds must be >= 0", reasons)
        self.assertIn("unknown event_type: 'rewind'", reasons)

    def test_ingest_quarantines_bad_titles_and_members(self):
        # T007 has a negative price; M006 has a 3-letter country code.
        self.assertEqual(len(self.titles), 6)
        self.assertEqual(len(self.title_q), 1)
        self.assertEqual(self.title_q.breaks[0].record_id, "T007")
        self.assertEqual(len(self.members), 5)
        self.assertEqual(len(self.member_q), 1)
        self.assertEqual(self.member_q.breaks[0].record_id, "M006")

    def test_sessionize_counts_and_first_session(self):
        self.assertEqual(len(self.sessions), 17)
        first = next(
            s
            for s in self.sessions
            if s["session_id"].startswith("M001:T001:2026-11-27T08:00")
        )
        self.assertEqual(first["listened_seconds"], 4200)  # 1800 + 0 + 2400
        self.assertFalse(first["completed"])
        self.assertEqual(first["event_count"], 3)

    def test_sessionize_finish_closes_session(self):
        finished = next(
            s
            for s in self.sessions
            if s["session_id"].startswith("M001:T001:2026-11-27T09:15")
        )
        self.assertTrue(finished["completed"])
        self.assertEqual(finished["listened_seconds"], 1200)  # 600 + 600

    def test_warehouse_row_counts(self):
        facts = self.conn.execute(
            "SELECT COUNT(*) FROM fact_listening_session"
        ).fetchone()[0]
        self.assertEqual(facts, 17)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM dim_title WHERE is_current = 1"
            ).fetchone()[0],
            6,
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM dim_member").fetchone()[0], 5
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM dim_date").fetchone()[0], 2
        )

    def test_warehouse_load_is_incremental(self):
        before = self.conn.execute(
            "SELECT COUNT(*) FROM fact_listening_session"
        ).fetchone()[0]
        # Re-running the same load on the same DB must not double-count.
        conn2 = pipeline.build_warehouse(
            self.db_path, self.sessions, self.titles, self.members
        )
        after = conn2.execute(
            "SELECT COUNT(*) FROM fact_listening_session"
        ).fetchone()[0]
        conn2.close()
        self.assertEqual(after, before)
        self.assertEqual(after, 17)

    def test_title_scd2_on_price_change(self):
        changed = [dict(t) for t in self.titles]
        for title in changed:
            if title["title_id"] == "T001":
                title["price_usd"] = 29.95
        conn2 = pipeline.build_warehouse(
            self.db_path, self.sessions, changed, self.members
        )
        rows = conn2.execute(
            "SELECT price_usd, is_current FROM dim_title "
            "WHERE title_id = 'T001' ORDER BY title_key"
        ).fetchall()
        conn2.close()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], (24.95, 0))  # old row closed
        self.assertEqual(rows[1], (29.95, 1))  # new current row

    def test_dq_checks_all_pass(self):
        checks = pipeline.run_dq_checks(self.conn, self.titles)
        self.assertTrue(checks, "expected at least one DQ check")
        self.assertTrue(all(c["status"] == "pass" for c in checks), checks)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM dq_alerts").fetchone()[0], 0
        )

    def test_dq_check_catches_overlong_session(self):
        self.conn.execute(
            "UPDATE fact_listening_session SET listened_seconds = 999999 "
            "WHERE session_id LIKE 'M001:T001%'"
        )
        self.conn.commit()
        checks = pipeline.run_dq_checks(self.conn, self.titles)
        overlong = next(
            c for c in checks if c["check"] == "session_within_title_duration"
        )
        self.assertEqual(overlong["status"], "fail")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM dq_alerts").fetchone()[0], 1
        )

    def test_retention_archives_old_rows(self):
        archived = pipeline.apply_retention(self.conn, as_of="2027-12-01")
        self.assertEqual(archived, 17)  # all sample rows predate the 365-day cutoff
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) FROM fact_listening_session WHERE archived = 0"
            ).fetchone()[0],
            0,
        )

    def test_retention_keeps_recent_rows(self):
        archived = pipeline.apply_retention(self.conn, as_of="2026-11-29")
        self.assertEqual(archived, 0)  # sample dates are within the 365-day window

    def test_compliance_classification_and_access(self):
        self.assertEqual(pipeline.classify_table("dim_member"), "restricted")
        self.assertEqual(
            pipeline.classify_table("fact_listening_session"), "confidential"
        )
        self.assertEqual(pipeline.classify_table("dim_title"), "internal")
        self.assertTrue(pipeline.can_access("dim_member", "privacy"))
        self.assertFalse(pipeline.can_access("dim_member", "analytics"))
        self.assertTrue(
            pipeline.can_access("fact_listening_session", "analytics")
        )
        self.assertFalse(pipeline.can_access("fact_listening_session", "product"))

    def test_reporting_top_title(self):
        top = reporting.top_titles(self.conn)
        self.assertEqual(top[0]["title"], "Signals in the Dark")
        self.assertEqual(top[0]["minutes"], 225.0)
        self.assertEqual(top[0]["listeners"], 2)

    def test_reporting_completion_by_genre(self):
        rates = {r["genre"]: r for r in reporting.completion_rate_by_genre(self.conn)}
        self.assertEqual(rates["mystery"]["sessions"], 4)
        self.assertEqual(rates["mystery"]["finished"], 2)
        self.assertEqual(rates["mystery"]["completion_pct"], 50.0)

    def test_reporting_daily_minutes(self):
        daily = reporting.daily_title_minutes(self.conn)
        self.assertEqual(len(daily), 8)  # distinct (date, title) pairs
        first_day = [r for r in daily if r["date"] == "2026-11-27"]
        self.assertEqual(sum(r["sessions"] for r in first_day), 7)

    def test_bi_csv_export(self):
        written = reporting.export_bi_csv(self.conn, self.tmp_path / "bi")
        self.assertEqual(len(written), 3)
        self.assertTrue(all(p.exists() and p.stat().st_size > 0 for p in written))
        names = {p.name for p in written}
        self.assertEqual(
            names,
            {
                "daily_title_minutes.csv",
                "completion_rate_by_genre.csv",
                "top_titles.csv",
            },
        )


if __name__ == "__main__":
    unittest.main()
