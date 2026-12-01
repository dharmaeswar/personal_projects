"""Demo the batch pipeline: seed stored telemetry across two hours,
backfill the window, and print the hourly rollups.

Usage:
    python run_batch_demo.py
"""

import json
import time

from event_intel.batch import backfill, list_rollups
from event_intel.store import EventStore


def main() -> None:
    store = EventStore()
    now = int(time.time())
    hour = (now // 3600) * 3600
    seed = [
        # (source_id, event_type, text, score, band, received_at)
        ("edge-1", "auth-failure", "Repeated failed logins from one IP", 82.0, "critical", hour - 3500),
        ("edge-1", "auth-failure", "Failed login burst, same user", 64.0, "watch", hour - 3400),
        ("edge-1", "auth-failure", "Single failed login", 18.0, "info", hour - 3300),
        ("edge-2", "malware", "Known bad hash seen in download", 91.0, "critical", hour - 3200),
        ("edge-1", "auth-failure", "Failed login burst, same user", 71.0, "watch", hour + 120),
        ("edge-2", "dns", "Unusual DNS query volume", 55.0, "watch", hour + 240),
    ]
    for source_id, event_type, text, score, band, received_at in seed:
        store.conn.execute(
            "INSERT INTO events (fingerprint, source_id, event_type, text,"
            " score, band, received_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"demo-{source_id}-{received_at}", source_id, event_type, text, score, band, received_at),
        )
        if score >= 40:
            event_id = store.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            store.conn.execute(
                "INSERT INTO alerts (event_id, severity, band, created_at)"
                " VALUES (?, ?, ?, ?)",
                (event_id, score, band, received_at),
            )
    store.conn.commit()
    summary = backfill(store.conn, hour - 3600, hour + 3600)
    print(json.dumps({"backfill": summary, "rollups": list_rollups(store.conn)}, indent=2))


if __name__ == "__main__":
    main()
