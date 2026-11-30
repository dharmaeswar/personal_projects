"""Stream transforms: dedupe, watermark/late handling, sessions, aggregates.

Mirrors a Dataflow / Beam streaming job (and the Spark Structured
Streaming equivalent): exactly-once dedupe on event id, event-time
watermarks with allowed lateness, session windows per user, and hourly
tumbling-window aggregates per campaign and channel.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

SESSION_GAP_MINUTES = 30


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def dedupe(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """Drop repeat event_ids, keeping the first copy; return (kept, dupes)."""
    seen: set[str] = set()
    kept, dupes = [], []
    for event in events:
        if event["event_id"] in seen:
            dupes.append(event)
        else:
            seen.add(event["event_id"])
            kept.append(event)
    return kept, dupes


def split_late(events: list[dict], watermark: datetime,
               allowed_lateness: timedelta = timedelta(hours=2)
               ) -> tuple[list[dict], list[dict]]:
    """Split on-time vs late events against an event-time watermark.

    Events older than watermark - allowed_lateness are late; they are
    flagged and counted, not dropped — the same rule the JD's warehouse
    applies to late-arriving marketing data.
    """
    cutoff = watermark - allowed_lateness
    on_time, late = [], []
    for event in events:
        if parse_time(event["event_time"]) < cutoff:
            late.append({**event, "late_arriving": 1})
        else:
            on_time.append(event)
    return on_time, late


def sessionize(events: list[dict],
               gap: timedelta = timedelta(minutes=SESSION_GAP_MINUTES)
               ) -> list[dict]:
    """Group a user's events into sessions split by an inactivity gap."""
    by_user: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        by_user[event["user_id"]].append(event)
    sessions = []
    for user_id, user_events in by_user.items():
        ordered = sorted(user_events, key=lambda e: e["event_time"])
        current = [ordered[0]]
        for event in ordered[1:]:
            prev = parse_time(current[-1]["event_time"])
            if parse_time(event["event_time"]) - prev > gap:
                sessions.append(_close_session(user_id, current))
                current = [event]
            else:
                current.append(event)
        sessions.append(_close_session(user_id, current))
    return sessions


def _close_session(user_id: str, events: list[dict]) -> dict:
    return {
        "user_id": user_id,
        "session_id": events[0]["session_id"],
        "start": events[0]["event_time"],
        "end": events[-1]["event_time"],
        "event_count": len(events),
        "conversions": sum(1 for e in events if e["event_type"] == "conversion"),
        "revenue": round(sum(e["value"] for e in events
                             if e["event_type"] == "conversion"), 2),
    }


def hourly_aggregates(events: list[dict]) -> list[dict]:
    """Tumbling 1-hour windows: impressions, clicks, conversions, revenue
    per campaign and channel — the gold aggregate marketing reads."""
    buckets: dict[tuple, dict] = {}
    for event in events:
        hour = event["event_time"][:13] + ":00:00"
        key = (hour, event["campaign_id"], event["channel"])
        row = buckets.setdefault(key, {
            "hour": hour, "campaign_id": event["campaign_id"],
            "channel": event["channel"], "impressions": 0, "clicks": 0,
            "conversions": 0, "signups": 0, "revenue": 0.0,
        })
        if event["event_type"] == "impression":
            row["impressions"] += 1
        elif event["event_type"] == "click":
            row["clicks"] += 1
        elif event["event_type"] == "conversion":
            row["conversions"] += 1
            row["revenue"] = round(row["revenue"] + event["value"], 2)
        elif event["event_type"] == "signup":
            row["signups"] += 1
    return [buckets[k] for k in sorted(buckets)]
