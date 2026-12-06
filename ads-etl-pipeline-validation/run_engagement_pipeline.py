"""Run the content-engagement batch pipeline and write the report.

Usage: python run_engagement_pipeline.py [--out DIR]
Streams synthetic content events (clicks, reads, impressions, shares)
through the EventConsumer, builds ODS -> DWD -> DWS layers in SQLite,
computes per-user features, checks layer freshness, and writes
engagement_report.json into <out> (default: engagement_tables).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ads_etl.engagement import (
    FreshnessMonitor,
    backfill,
    daily_engagement,
    seed_engagement_events,
    to_dwd,
    to_ods,
    user_features,
    write_engagement_tables,
)
from ads_etl.streaming import EventConsumer, consume_all_in_batches


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="engagement_tables")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    out = Path(args.out)
    if not out.is_absolute():
        out = root / out
    out.mkdir(parents=True, exist_ok=True)

    clean, bad = seed_engagement_events()
    all_events = clean + bad

    # Streaming ingest: produce to the topic, consume in committed batches.
    consumer = EventConsumer(topic="content_events")
    consumer.produce([e.__dict__ for e in all_events])
    streamed = consume_all_in_batches(consumer, batch_size=50)

    monitor = FreshnessMonitor()
    # Rebuild dataclass events from the streamed dicts for the typed path.
    from ads_etl.engagement import EngagementEvent

    events = [EngagementEvent(**d) for d in streamed]
    ods_rows = to_ods(events)
    monitor.mark_complete("ODS")
    dwd_rows, quarantined = to_dwd(ods_rows)
    monitor.mark_complete("DWD")
    dws_rows = daily_engagement(dwd_rows)
    features = user_features(dwd_rows)
    monitor.mark_complete("DWS")

    db_path = out / "engagement.db"
    conn = sqlite3.connect(str(db_path))
    write_engagement_tables(conn, dwd_rows, dws_rows, features)
    conn.close()

    # Backfill check: re-running the full range must reproduce the DWS rows.
    backfilled = backfill(events, "2026-10-01", "2026-11-30")
    backfill_matches = backfilled == dws_rows

    now = datetime.now(timezone.utc)
    freshness = {layer: monitor.check(layer, now) for layer in ("ODS", "DWD", "DWS")}
    report = {
        "events_streamed": len(streamed),
        "ods_rows": len(ods_rows),
        "dwd_rows": len(dwd_rows),
        "quarantined_rows": len(quarantined),
        "quarantine_reasons": sorted({q.reason for q in quarantined}),
        "late_arriving_rows": sum(r["late_arriving"] for r in dwd_rows),
        "dws_rows": len(dws_rows),
        "user_feature_rows": len(features),
        "backfill_matches_dws": backfill_matches,
        "freshness": freshness,
    }
    (out / "engagement_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
