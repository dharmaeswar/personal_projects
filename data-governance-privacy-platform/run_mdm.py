"""End-to-end demo: master data management across Snowflake, S3, Postgres.

Seeds six synthetic customer records for three real people across three
source systems, runs the match/merge pipeline, and prints the golden
records with per-field provenance. Writes mdm_report.txt and
mdm_report.json next to this file.

All data is synthetic and seeded in code. No real company or customer
data appears anywhere, and nothing here touches a real MDM hub.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Dict

from governance.mdm import MDMEngine, SourceRecord

HERE = os.path.dirname(os.path.abspath(__file__))


def seed_records() -> list:
    t1 = datetime(2026, 12, 1, 9, 0)
    t2 = datetime(2026, 12, 3, 9, 0)
    t3 = datetime(2026, 12, 5, 9, 0)
    return [
        # Person A: same SSN in Snowflake and S3, plus a Postgres record
        # with a typo'd name and the same date of birth (fuzzy match).
        SourceRecord("Snowflake", "SF-101", fields={
            "full_name": "Alicia Gomez", "date_of_birth": "1988-04-12",
            "ssn": "123-45-6789", "account_number": "ACCT-9001",
            "email": "alicia.gomez@example.com", "phone": "555-010-1001",
        }, updated_at=t2),
        SourceRecord("S3", "S3-201", fields={
            "full_name": "Alicia Gomez", "date_of_birth": "1988-04-12",
            "ssn": "123-45-6789", "account_number": "ACCT-9001",
            "email": "alicia.gomez@example.com", "phone": "555-010-1999",
        }, updated_at=t3),
        SourceRecord("Postgres", "PG-301", fields={
            "full_name": "Alicia Gomezz", "date_of_birth": "1988-04-12",
            "phone": "555-010-1001",
        }, updated_at=t1),
        # Person B: one record only — no merge.
        SourceRecord("Snowflake", "SF-102", fields={
            "full_name": "Brian Chen", "date_of_birth": "1991-07-23",
            "ssn": "987-65-4321", "account_number": "ACCT-9002",
            "email": "brian.chen@example.com", "phone": "555-010-2002",
        }, updated_at=t2),
        # Person C: same name as A is a different person — conflicting SSN
        # blocks the fuzzy match, so no false merge.
        SourceRecord("Postgres", "PG-302", fields={
            "full_name": "Alicia Gomez", "date_of_birth": "1975-11-30",
            "ssn": "111-22-3333", "account_number": "ACCT-9003",
            "email": "alicia.gomez1975@example.com", "phone": "555-010-3003",
        }, updated_at=t1),
        # Person D: email-only match across Snowflake and S3.
        SourceRecord("Snowflake", "SF-103", fields={
            "full_name": "Dana Okafor", "date_of_birth": "1985-02-14",
            "account_number": "ACCT-9004",
            "email": "dana.okafor@example.com", "phone": "555-010-4004",
        }, updated_at=t1),
        SourceRecord("S3", "S3-202", fields={
            "full_name": "Dana Okafor", "date_of_birth": "1985-02-14",
            "account_number": "ACCT-9004",
            "email": "dana.okafor@example.com", "phone": "555-010-4444",
        }, updated_at=t3),
    ]


def build_demo() -> Dict[str, object]:
    engine = MDMEngine()
    golden, stats = engine.run(seed_records())
    lines = ["Master Data Management — golden records",
             f"source records: {stats['source_records']}",
             f"clusters: {stats['clusters']}",
             f"golden records: {stats['golden_records']}",
             f"records merged: {stats['records_merged']}",
             f"multi-source clusters: {stats['multi_source_clusters']}",
             ""]
    report_golden = []
    for record in golden:
        lines.append(f"{record.golden_id} ({record.entity}) "
                     f"from {', '.join(record.source_record_ids)}")
        for reason in record.match_reasons:
            lines.append(f"  match: {reason}")
        for name in sorted(record.fields):
            system, rid = record.provenance[name]
            lines.append(f"  {name}: {record.fields[name]!r} "
                         f"(from {system} {rid})")
        analyst_view = record.view("analyst")
        lines.append(f"  analyst view ssn: {analyst_view.get('ssn')}")
        lines.append("")
        report_golden.append({
            "golden_id": record.golden_id,
            "fields": {k: str(v) for k, v in record.fields.items()},
            "provenance": {k: list(v) for k, v in record.provenance.items()},
            "source_record_ids": record.source_record_ids,
            "match_reasons": record.match_reasons,
            "analyst_view_ssn": str(analyst_view.get("ssn")),
        })
    report = {"stats": stats, "golden_records": report_golden}
    text = "\n".join(lines)
    with open(os.path.join(HERE, "mdm_report.txt"), "w") as fh:
        fh.write(text + "\n")
    with open(os.path.join(HERE, "mdm_report.json"), "w") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(text)
    return report


if __name__ == "__main__":
    build_demo()
