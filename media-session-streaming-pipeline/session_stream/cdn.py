"""CDN delivery telemetry for streaming media: edge-log ingestion and
delivery-quality aggregates.

Content Delivery Engineering cares about what happens after the session
events: did the CDN serve the bytes from cache, from which point of
presence, and did viewers rebuffer? This module models the CDN edge logs
that sit next to the session stream — one delivery record per segment
fetch — and turns them into the cache-hit and rebuffer aggregates a
delivery team watches. All data is synthetic and seeded; nothing here
describes a real CDN's traffic or a real platform's delivery performance.
"""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd

from .events import TITLES

# Edge points of presence serving the synthetic audience.
POPS = ("iad", "lax", "ord", "dfw", "lhr")
CACHE_STATUSES = ("HIT", "MISS", "STALE", "BYPASS")
REQUIRED_FIELDS = (
    "delivery_id", "session_id", "title_id", "pop", "cache_status",
    "bytes_delivered", "rebuffer_seconds", "bitrate_kbps", "event_ts",
)
MAX_BITRATE_KBPS = 25000
MAX_REBUFFER_SECONDS = 3600.0


def generate_delivery_events(n_events: int = 200, seed: int = 42,
                              start: datetime | None = None) -> list[dict]:
    """Generate synthetic CDN edge-log records.

    Each record is one segment fetch: which PoP served it, whether it was
    a cache hit, how many bytes were delivered, and how long the viewer
    rebuffered while waiting for it. A small share of records are
    deliberately dirty (negative bytes, unknown PoP) so the quality
    stage has something to quarantine.
    """
    rng = random.Random(seed)
    base = start or datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    events: list[dict] = []
    for _ in range(n_events):
        dirty = rng.random()
        pop = rng.choice(POPS)
        if dirty < 0.03:
            pop = "xx9"  # unknown PoP: quarantined, never loaded
        status = rng.choices(
            CACHE_STATUSES, weights=[0.82, 0.12, 0.04, 0.02])[0]
        bitrate = rng.choice([2500, 4500, 8000, 12000])
        # A cache miss fetches from origin, so it is slower: more rebuffer.
        rebuffer = rng.uniform(0.0, 0.4) if status == "HIT" \
            else rng.uniform(0.0, 6.0)
        n_bytes = bitrate * 125 * rng.randrange(2, 11)
        if dirty < 0.02:
            n_bytes = -n_bytes  # negative bytes: quarantined
        events.append({
            "delivery_id": str(uuid.UUID(int=rng.getrandbits(128))),
            "session_id": str(uuid.UUID(int=rng.getrandbits(128))),
            "title_id": rng.choice(TITLES),
            "pop": pop,
            "cache_status": status,
            "bytes_delivered": n_bytes,
            "rebuffer_seconds": round(rebuffer, 3),
            "bitrate_kbps": bitrate,
            "event_ts": base + timedelta(seconds=rng.randrange(0, 36000)),
        })
    return events


def check_delivery(event: dict) -> list[str]:
    """Return the list of quality issues for one delivery record."""
    issues: list[str] = []
    for f in REQUIRED_FIELDS:
        if f not in event or event[f] is None or event[f] == "":
            issues.append(f"missing:{f}")
    if issues:
        return issues
    if event["pop"] not in POPS:
        issues.append(f"bad_pop:{event['pop']}")
    if event["cache_status"] not in CACHE_STATUSES:
        issues.append(f"bad_cache_status:{event['cache_status']}")
    try:
        if float(event["bytes_delivered"]) < 0:
            issues.append("negative_bytes")
    except (TypeError, ValueError):
        issues.append("bad_bytes")
    try:
        if float(event["rebuffer_seconds"]) < 0:
            issues.append("negative_rebuffer")
        elif float(event["rebuffer_seconds"]) > MAX_REBUFFER_SECONDS:
            issues.append("rebuffer_too_large")
    except (TypeError, ValueError):
        issues.append("bad_rebuffer")
    try:
        if float(event["bitrate_kbps"]) < 0:
            issues.append("negative_bitrate")
        elif float(event["bitrate_kbps"]) > MAX_BITRATE_KBPS:
            issues.append("bitrate_too_large")
    except (TypeError, ValueError):
        issues.append("bad_bitrate")
    return issues


def cleanse_deliveries(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split delivery records into good rows and quarantined rows.

    Quarantined rows keep their reason attached and are never dropped
    silently. Duplicate delivery ids are quarantined as re-deliveries.
    """
    good: list[dict] = []
    quarantined: list[dict] = []
    seen: set[str] = set()
    for ev in events:
        issues = check_delivery(ev)
        if not issues and ev["delivery_id"] in seen:
            issues = ["duplicate_delivery_id"]
        if issues:
            row = dict(ev)
            row["quarantine_reason"] = ";".join(issues)
            quarantined.append(row)
        else:
            seen.add(ev["delivery_id"])
            good.append(ev)
    return good, quarantined


def quarantine_summary(quarantined: list[dict]) -> dict[str, int]:
    """Count quarantined delivery rows by reason."""
    counts: dict[str, int] = {}
    for row in quarantined:
        reason = row.get("quarantine_reason", "unknown")
        counts[reason] = counts.get(reason, 0) + 1
    return counts


def to_frame(events: list[dict]) -> pd.DataFrame:
    """Convert delivery records to a DataFrame with a datetime index."""
    df = pd.DataFrame(events)
    if not df.empty:
        df["event_ts"] = pd.to_datetime(df["event_ts"], utc=True)
    return df


def cache_hit_ratio(df: pd.DataFrame) -> dict:
    """Cache-hit ratio overall and per PoP (HIT / all served fetches)."""
    if df.empty:
        return {"overall": None, "by_pop": {}}
    overall = float((df["cache_status"] == "HIT").mean())
    by_pop = {
        pop: round(float((g["cache_status"] == "HIT").mean()), 4)
        for pop, g in df.groupby("pop")
    }
    return {"overall": round(overall, 4), "by_pop": by_pop}


def rebuffer_by_pop(df: pd.DataFrame) -> pd.DataFrame:
    """Total and mean rebuffer seconds per PoP, worst PoP first."""
    if df.empty:
        return pd.DataFrame(columns=[
            "pop", "fetches", "total_rebuffer_seconds",
            "mean_rebuffer_seconds", "pct_fetches_with_rebuffer"])
    out = (
        df.assign(had_rebuffer=df["rebuffer_seconds"] > 0)
        .groupby("pop")
        .agg(fetches=("delivery_id", "count"),
             total_rebuffer_seconds=("rebuffer_seconds", "sum"),
             mean_rebuffer_seconds=("rebuffer_seconds", "mean"),
             pct_fetches_with_rebuffer=("had_rebuffer", "mean"))
        .reset_index()
        .sort_values("total_rebuffer_seconds", ascending=False)
    )
    out["total_rebuffer_seconds"] = out["total_rebuffer_seconds"].round(3)
    out["mean_rebuffer_seconds"] = out["mean_rebuffer_seconds"].round(3)
    out["pct_fetches_with_rebuffer"] = out["pct_fetches_with_rebuffer"].round(4)
    return out


def delivery_quality_report(df: pd.DataFrame) -> dict:
    """One delivery-quality summary: bytes, hit ratio, rebuffer, worst PoP.

    This is the aggregate a Content Delivery Engineering on-call watches:
    how much the CDN served, how much came from cache, and where viewers
    waited longest.
    """
    if df.empty:
        return {"fetches": 0, "total_bytes": 0, "cache_hit_ratio": None,
                "total_rebuffer_seconds": 0.0, "worst_pop": None,
                "worst_pop_rebuffer_seconds": 0.0}
    hits = cache_hit_ratio(df)
    rebuf = rebuffer_by_pop(df)
    worst = rebuf.iloc[0]
    return {
        "fetches": int(len(df)),
        "total_bytes": int(df["bytes_delivered"].sum()),
        "cache_hit_ratio": hits["overall"],
        "cache_hit_ratio_by_pop": hits["by_pop"],
        "total_rebuffer_seconds": round(float(df["rebuffer_seconds"].sum()), 3),
        "worst_pop": str(worst["pop"]),
        "worst_pop_rebuffer_seconds": float(worst["total_rebuffer_seconds"]),
    }
