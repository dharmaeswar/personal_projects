"""Run the audiobook listening ETL end to end on the sample data.

Usage: python run_pipeline.py [--db warehouse.db] [--out bi/]
Prints ingest counts, quarantine reasons, DQ check results and the top
titles, so a run can be checked at a glance.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from listening_etl import pipeline, reporting

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the listening ETL pipeline")
    parser.add_argument("--db", default=str(ROOT / "warehouse.db"))
    parser.add_argument("--out", default=str(ROOT / "bi"))
    args = parser.parse_args()

    events, event_q = pipeline.ingest_events(pipeline.load_json(ROOT / "data" / "listening_events.json"))
    titles, title_q = pipeline.ingest_titles(pipeline.load_json(ROOT / "data" / "titles.json"))
    members, member_q = pipeline.ingest_members(pipeline.load_json(ROOT / "data" / "members.json"))
    print(f"events: {len(events)} valid, {len(event_q)} quarantined")
    print(f"titles: {len(titles)} valid, {len(title_q)} quarantined")
    print(f"members: {len(members)} valid, {len(member_q)} quarantined")
    for item in event_q.breaks + title_q.breaks + member_q.breaks:
        print(f"  quarantined {item.record_id}: {item.reason}")

    sessions = pipeline.sessionize(events)
    print(f"sessions: {len(sessions)}")

    db_path = Path(args.db)
    if db_path.exists():
        db_path.unlink()  # a fresh demo run; production loads are incremental
    conn = pipeline.build_warehouse(db_path, sessions, titles, members)
    checks = pipeline.run_dq_checks(conn, titles)
    for check in checks:
        print(f"dq {check['check']}: {check['status']} ({check['detail']})")
    archived = pipeline.apply_retention(conn, as_of="2026-11-29")
    print(f"retention: {archived} fact rows archived")

    written = reporting.export_bi_csv(conn, args.out)
    print("BI datasets:")
    for path in written:
        print(f"  {path}")
    print("Top titles by listening minutes:")
    for row in reporting.top_titles(conn):
        print(f"  {row['title']} — {row['minutes']} min, {row['listeners']} listeners")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
