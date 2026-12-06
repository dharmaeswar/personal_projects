"""Content-engagement batch pipeline: ODS -> DWD -> DWS warehouse layers.

Models the batch side of a data-infra team's platform for a content feed
(clicks, reads, impressions, shares on articles): raw user events arrive
through the streaming consumer, are cleaned and deduplicated into the
DWD layer, and are aggregated into the DWS layer as daily per-content
engagement and per-user feature tables. A backfill reprocesses a date
range idempotently, and a freshness monitor raises an alert when a layer
misses its SLA.

Everything runs on plain Python + the standard library (SQLite for the
warehouse tables). The layering, GROUP BY aggregation, partitioning by
event date, and freshness SLA mirror what the same design does as a
Spark batch job over a real warehouse; no cluster, broker, or cloud
account is involved, and nothing here claims a production run.
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

VALID_TYPES = ("impression", "click", "read", "share")

# Events dated before this arrived after the watermark: late, but valid.
WATERMARK_TS = "2026-11-01T00:00:00"

# event_id -> violation planted on that appended row.
PLANTED_VIOLATIONS = {
    "duplicate event_id": 2,
    "unknown event_type": 2,
    "negative dwell": 2,
    "null user_id": 2,
}


@dataclass
class EngagementEvent:
    event_id: str
    user_id: str
    content_id: str
    event_type: str
    event_ts: str  # ISO "YYYY-MM-DDTHH:MM:SS"
    dwell_seconds: int = 0


@dataclass
class QuarantinedRow:
    event_id: str
    reason: str


def validate_event(event: EngagementEvent) -> str | None:
    """Return the violation reason, or None when the event is clean."""
    if not event.user_id:
        return "null user_id"
    if event.event_type not in VALID_TYPES:
        return "unknown event_type"
    if event.dwell_seconds < 0:
        return "negative dwell"
    if event.event_type == "read" and event.dwell_seconds == 0:
        return "read with zero dwell"
    return None


def seed_engagement_events(seed: int = 7) -> tuple[list[EngagementEvent], list[EngagementEvent]]:
    """Deterministic synthetic events: 120 clean rows + planted bad rows.

    Returns (clean, bad) where ``bad`` rows each carry one planted
    violation. Two clean rows are late-arriving (October dates, before
    the November watermark): valid data that arrived late.
    """
    rng = random.Random(seed)
    users = [f"user_{i:03d}" for i in range(20)]
    contents = [f"article_{i:03d}" for i in range(15)]
    clean: list[EngagementEvent] = []
    base = datetime(2026, 11, 3, 8, 0, 0)
    for i in range(120):
        etype = rng.choice(VALID_TYPES)
        dwell = rng.randint(5, 420) if etype == "read" else rng.randint(0, 30)
        ts = base + timedelta(hours=rng.randint(0, 71), minutes=rng.randint(0, 59))
        clean.append(
            EngagementEvent(
                event_id=f"eng_{i:04d}",
                user_id=rng.choice(users),
                content_id=rng.choice(contents),
                event_type=etype,
                event_ts=ts.strftime("%Y-%m-%dT%H:%M:%S"),
                dwell_seconds=dwell,
            )
        )
    # Two late-arriving clean rows (October, before the watermark).
    for j, day in enumerate((28, 30)):
        clean.append(
            EngagementEvent(
                event_id=f"eng_late_{j}",
                user_id=users[j],
                content_id=contents[j],
                event_type="read",
                event_ts=f"2026-10-{day}T09:15:00",
                dwell_seconds=180,
            )
        )
    bad: list[EngagementEvent] = []
    n = 0
    for reason, count in PLANTED_VIOLATIONS.items():
        for _ in range(count):
            src = clean[n % len(clean)]
            n += 1
            if reason == "duplicate event_id":
                bad.append(EngagementEvent(src.event_id, src.user_id, src.content_id,
                                           src.event_type, src.event_ts, src.dwell_seconds))
            elif reason == "unknown event_type":
                bad.append(EngagementEvent(f"eng_bad_{n}", src.user_id, src.content_id,
                                           "hover", src.event_ts, 10))
            elif reason == "negative dwell":
                bad.append(EngagementEvent(f"eng_bad_{n}", src.user_id, src.content_id,
                                           "read", src.event_ts, -45))
            elif reason == "null user_id":
                bad.append(EngagementEvent(f"eng_bad_{n}", "", src.content_id,
                                           "click", src.event_ts, 5))
    return clean, bad


def to_ods(events: list[EngagementEvent]) -> list[dict]:
    """ODS layer: raw ingest, nothing cleaned, bad rows visible."""
    return [
        {
            "event_id": e.event_id,
            "user_id": e.user_id,
            "content_id": e.content_id,
            "event_type": e.event_type,
            "event_ts": e.event_ts,
            "dwell_seconds": e.dwell_seconds,
        }
        for e in events
    ]


def to_dwd(ods_rows: list[dict]) -> tuple[list[dict], list[QuarantinedRow]]:
    """DWD layer: validated, deduplicated rows; late rows flagged, not dropped.

    Returns (clean_rows, quarantined). Each clean row gains
    ``late_arriving`` (1 when dated before the watermark) and
    ``event_date`` (the partition key).
    """
    seen: set[str] = set()
    clean: list[dict] = []
    quarantined: list[QuarantinedRow] = []
    for row in ods_rows:
        event = EngagementEvent(**{k: row[k] for k in
                                   ("event_id", "user_id", "content_id", "event_type",
                                    "event_ts", "dwell_seconds")})
        reason = validate_event(event)
        if reason is not None:
            quarantined.append(QuarantinedRow(event.event_id, reason))
            continue
        if row["event_id"] in seen:
            quarantined.append(QuarantinedRow(row["event_id"], "duplicate event_id"))
            continue
        seen.add(row["event_id"])
        out = dict(row)
        out["event_date"] = row["event_ts"][:10]
        out["late_arriving"] = 1 if row["event_ts"] < WATERMARK_TS else 0
        clean.append(out)
    return clean, quarantined


def daily_engagement(dwd_rows: list[dict]) -> list[dict]:
    """DWS layer: daily per-content aggregates (Spark GROUP BY shape).

    One row per (event_date, content_id): impressions, clicks, reads,
    shares, click-through rate (clicks / impressions, 0 when there are
    none) and average read dwell in seconds.
    """
    groups: dict[tuple[str, str], dict] = {}
    for row in dwd_rows:
        key = (row["event_date"], row["content_id"])
        agg = groups.setdefault(key, {
            "event_date": row["event_date"], "content_id": row["content_id"],
            "impressions": 0, "clicks": 0, "reads": 0, "shares": 0,
            "read_dwell_total": 0, "read_count": 0,
        })
        agg[row["event_type"] + "s"] += 1
        if row["event_type"] == "read":
            agg["read_dwell_total"] += row["dwell_seconds"]
            agg["read_count"] += 1
    out = []
    for agg in sorted(groups.values(), key=lambda a: (a["event_date"], a["content_id"])):
        impressions = agg["impressions"]
        out.append({
            "event_date": agg["event_date"],
            "content_id": agg["content_id"],
            "impressions": impressions,
            "clicks": agg["clicks"],
            "reads": agg["reads"],
            "shares": agg["shares"],
            "ctr": round(agg["clicks"] / impressions, 4) if impressions else 0.0,
            "avg_read_dwell_s": round(agg["read_dwell_total"] / agg["read_count"], 1)
            if agg["read_count"] else 0.0,
        })
    return out


def user_features(dwd_rows: list[dict]) -> list[dict]:
    """DWS layer: per-user feature table for recommendation / ranking use.

    One row per user: total events, distinct content seen, total read
    dwell in seconds, and active days.
    """
    users: dict[str, dict] = {}
    for row in dwd_rows:
        feat = users.setdefault(row["user_id"], {
            "user_id": row["user_id"], "total_events": 0,
            "content_ids": set(), "total_dwell_s": 0, "dates": set(),
        })
        feat["total_events"] += 1
        feat["content_ids"].add(row["content_id"])
        feat["total_dwell_s"] += row["dwell_seconds"]
        feat["dates"].add(row["event_date"])
    return [
        {
            "user_id": f["user_id"],
            "total_events": f["total_events"],
            "distinct_content": len(f["content_ids"]),
            "total_dwell_s": f["total_dwell_s"],
            "active_days": len(f["dates"]),
        }
        for f in sorted(users.values(), key=lambda x: x["user_id"])
    ]


def backfill(events: list[EngagementEvent], start_date: str, end_date: str) -> list[dict]:
    """Reprocess one date range (inclusive) and return its DWS aggregates.

    Idempotent: the same range over the same events always returns the
    same rows, because DWD deduplicates by event_id before aggregating.
    """
    ods = to_ods(events)
    in_range = [r for r in ods if start_date <= r["event_ts"][:10] <= end_date]
    dwd, _ = to_dwd(in_range)
    return daily_engagement(dwd)


@dataclass
class FreshnessMonitor:
    """Track when each warehouse layer last completed; flag SLA misses."""

    sla_minutes: dict[str, int] = field(default_factory=lambda: {
        "ODS": 60, "DWD": 120, "DWS": 180,
    })
    completed_at: dict[str, datetime] = field(default_factory=dict)

    def mark_complete(self, layer: str, when: datetime | None = None) -> None:
        self.completed_at[layer] = when or datetime.now(timezone.utc)

    def check(self, layer: str, now: datetime | None = None) -> dict:
        """Return status dict: ok / stale / never_ran, plus minutes since run."""
        now = now or datetime.now(timezone.utc)
        last = self.completed_at.get(layer)
        if last is None:
            return {"layer": layer, "status": "never_ran",
                    "minutes_since_run": None, "alert": f"ALERT: {layer} has never run"}
        minutes = (now - last).total_seconds() / 60
        sla = self.sla_minutes.get(layer, 60)
        if minutes > sla:
            return {"layer": layer, "status": "stale",
                    "minutes_since_run": round(minutes, 1),
                    "alert": f"ALERT: {layer} is {minutes:.0f} min old, SLA is {sla} min"}
        return {"layer": layer, "status": "ok",
                "minutes_since_run": round(minutes, 1), "alert": None}


def write_engagement_tables(conn: sqlite3.Connection, dwd_rows: list[dict],
                            dws_rows: list[dict], features: list[dict]) -> None:
    """Persist the DWD and DWS layers to SQLite (warehouse tables)."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS engagement_dwd (
            event_id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
            content_id TEXT NOT NULL, event_type TEXT NOT NULL,
            event_ts TEXT NOT NULL, dwell_seconds INTEGER NOT NULL,
            event_date TEXT NOT NULL, late_arriving INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS engagement_dws_daily (
            event_date TEXT NOT NULL, content_id TEXT NOT NULL,
            impressions INTEGER NOT NULL, clicks INTEGER NOT NULL,
            reads INTEGER NOT NULL, shares INTEGER NOT NULL,
            ctr REAL NOT NULL, avg_read_dwell_s REAL NOT NULL,
            PRIMARY KEY (event_date, content_id));
        CREATE TABLE IF NOT EXISTS user_features (
            user_id TEXT PRIMARY KEY, total_events INTEGER NOT NULL,
            distinct_content INTEGER NOT NULL, total_dwell_s INTEGER NOT NULL,
            active_days INTEGER NOT NULL);
        """
    )
    conn.executemany(
        "INSERT OR REPLACE INTO engagement_dwd VALUES "
        "(:event_id, :user_id, :content_id, :event_type, :event_ts,"
        " :dwell_seconds, :event_date, :late_arriving)",
        dwd_rows,
    )
    conn.executemany(
        "INSERT OR REPLACE INTO engagement_dws_daily VALUES "
        "(:event_date, :content_id, :impressions, :clicks, :reads, :shares,"
        " :ctr, :avg_read_dwell_s)",
        dws_rows,
    )
    conn.executemany(
        "INSERT OR REPLACE INTO user_features VALUES "
        "(:user_id, :total_events, :distinct_content, :total_dwell_s, :active_days)",
        features,
    )
    conn.commit()
