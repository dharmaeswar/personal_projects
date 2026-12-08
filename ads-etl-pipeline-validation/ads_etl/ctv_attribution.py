"""CTV (connected TV) view-through attribution pipeline.

Models the batch side of a CTV advertising platform's data infrastructure
(tvScientific-style): ad impressions served to households on connected-TV
devices are joined to later conversions from the same household, and each
conversion is attributed to the most recent qualifying impression inside a
lookback window (last-touch view-through attribution). Bad impression rows
are quarantined with a reason instead of being dropped silently, and the
gold attribution table is built with a real SQL GROUP BY, the same shape a
Spark SQL job would use over a warehouse table.

Everything runs on plain Python + the standard library (sqlite3 for the
gold build). No Spark cluster, broker, or cloud account is involved, and
nothing here claims a production run. The attribution logic maps
one-to-one onto a Spark job: validation is a filter, the household join is
a join on household_id with a time-range condition, and the gold table is
a GROUP BY over the attributed rows.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

# A view-through impression only counts when the household converts within
# this many days of seeing the ad.
LOOKBACK_DAYS = 7

# A single CTV ad slot never runs longer than one hour.
MAX_VIEW_SECONDS = 3600

# A view only counts as a real exposure when the household watched at
# least this long (skipped / bounced impressions do not attribute).
MIN_VIEW_SECONDS = 5


@dataclass
class CTVImpression:
    event_id: str
    household_id: str
    device_id: str
    campaign_id: str
    creative_id: str
    event_ts: str  # ISO "YYYY-MM-DDTHH:MM:SS"
    view_seconds: int = 0


@dataclass
class Conversion:
    conversion_id: str
    household_id: str
    event_ts: str  # ISO "YYYY-MM-DDTHH:MM:SS"
    revenue: float = 0.0


@dataclass
class QuarantinedRow:
    event_id: str
    reason: str


@dataclass
class Attribution:
    conversion_id: str
    household_id: str
    campaign_id: str
    creative_id: str
    impression_event_id: str
    impression_ts: str
    conversion_ts: str
    revenue: float
    days_to_convert: float


def parse_ts(value: str) -> datetime:
    """Parse an ISO timestamp, raising ValueError on a bad value."""
    return datetime.fromisoformat(value)


def validate_impression(event: CTVImpression) -> str | None:
    """Return the violation reason, or None when the impression is clean."""
    if not event.household_id:
        return "null household_id"
    if not event.campaign_id:
        return "null campaign_id"
    if not event.creative_id:
        return "null creative_id"
    if event.view_seconds < 0:
        return "negative view_seconds"
    if event.view_seconds > MAX_VIEW_SECONDS:
        return "view_seconds exceeds slot length"
    try:
        parse_ts(event.event_ts)
    except ValueError:
        return "bad event_ts"
    return None


def validate_conversion(event: Conversion) -> str | None:
    """Return the violation reason, or None when the conversion is clean."""
    if not event.household_id:
        return "null household_id"
    if event.revenue < 0:
        return "negative revenue"
    try:
        parse_ts(event.event_ts)
    except ValueError:
        return "bad event_ts"
    return None


def clean_impressions(
    events: list[CTVImpression],
) -> tuple[list[CTVImpression], list[QuarantinedRow]]:
    """Split impressions into clean rows and quarantined rows (with reasons)."""
    clean: list[CTVImpression] = []
    quarantined: list[QuarantinedRow] = []
    seen: set[str] = set()
    for event in events:
        if event.event_id in seen:
            quarantined.append(QuarantinedRow(event.event_id, "duplicate event_id"))
            continue
        seen.add(event.event_id)
        reason = validate_impression(event)
        if reason is not None:
            quarantined.append(QuarantinedRow(event.event_id, reason))
        else:
            clean.append(event)
    return clean, quarantined


def attribute_conversions(
    impressions: list[CTVImpression],
    conversions: list[Conversion],
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[list[Attribution], list[Conversion]]:
    """Attribute each conversion to its most recent qualifying impression.

    A qualifying impression is from the same household, watched at least
    MIN_VIEW_SECONDS, and aired no earlier than ``lookback_days`` before
    the conversion and not after it. The most recent qualifying impression
    wins (last-touch). Conversions with no qualifying impression are
    returned unattributed, not dropped.
    """
    by_household: dict[str, list[CTVImpression]] = {}
    for imp in impressions:
        if imp.view_seconds < MIN_VIEW_SECONDS:
            continue
        by_household.setdefault(imp.household_id, []).append(imp)
    for imps in by_household.values():
        imps.sort(key=lambda e: e.event_ts)

    attributed: list[Attribution] = []
    unattributed: list[Conversion] = []
    window = timedelta(days=lookback_days)
    for conv in conversions:
        conv_ts = parse_ts(conv.event_ts)
        best: CTVImpression | None = None
        for imp in by_household.get(conv.household_id, []):
            imp_ts = parse_ts(imp.event_ts)
            if imp_ts > conv_ts:
                break
            if conv_ts - imp_ts > window:
                continue
            best = imp
        if best is None:
            unattributed.append(conv)
            continue
        imp_ts = parse_ts(best.event_ts)
        attributed.append(
            Attribution(
                conversion_id=conv.conversion_id,
                household_id=conv.household_id,
                campaign_id=best.campaign_id,
                creative_id=best.creative_id,
                impression_event_id=best.event_id,
                impression_ts=best.event_ts,
                conversion_ts=conv.event_ts,
                revenue=conv.revenue,
                days_to_convert=(conv_ts - imp_ts).total_seconds() / 86400.0,
            )
        )
    return attributed, unattributed


def build_gold_attribution(attributions: list[Attribution]) -> list[dict]:
    """Gold table: attributed conversions and revenue per campaign (SQL GROUP BY).

    Built with a real sqlite3 GROUP BY over the attributed rows, the same
    shape as a Spark SQL gold aggregate. One row per campaign, ordered by
    attributed revenue descending.
    """
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            "CREATE TABLE attributed (campaign_id TEXT, revenue REAL, conversion_id TEXT)"
        )
        conn.executemany(
            "INSERT INTO attributed VALUES (?, ?, ?)",
            [(a.campaign_id, a.revenue, a.conversion_id) for a in attributions],
        )
        rows = conn.execute(
            "SELECT campaign_id, COUNT(*) AS conversions, ROUND(SUM(revenue), 2) "
            "AS revenue, ROUND(AVG(revenue), 2) AS avg_revenue "
            "FROM attributed GROUP BY campaign_id ORDER BY revenue DESC"
        ).fetchall()
        return [
            {
                "campaign_id": r[0],
                "conversions": r[1],
                "revenue": r[2],
                "avg_revenue": r[3],
            }
            for r in rows
        ]
    finally:
        conn.close()


def generate_ctv_events(seed: int = 42) -> tuple[list[CTVImpression], list[Conversion]]:
    """Seeded synthetic CTV impressions + conversions for demos and tests.

    Three households, two campaigns. Household H1 sees campaign C1 then
    converts inside the window; household H2 sees C2 and converts after
    the window (unattributed); household H3 converts with no impression
    at all (unattributed). A few planted bad rows exercise quarantine.
    """
    import random

    rng = random.Random(seed)
    base = datetime(2026, 12, 1, 20, 0, 0)
    impressions = [
        CTVImpression("imp-001", "H1", "TV-1", "C1", "CR-1",
                      (base).isoformat(), view_seconds=120),
        CTVImpression("imp-002", "H1", "TV-1", "C1", "CR-2",
                      (base + timedelta(hours=2)).isoformat(), view_seconds=300),
        CTVImpression("imp-003", "H2", "TV-2", "C2", "CR-3",
                      (base).isoformat(), view_seconds=60),
        # Planted bad rows: quarantined, never attributed.
        CTVImpression("imp-004", "", "TV-3", "C1", "CR-1",
                      (base).isoformat(), view_seconds=90),
        CTVImpression("imp-005", "H3", "TV-3", "C2", "CR-3",
                      (base).isoformat(), view_seconds=-10),
        CTVImpression("imp-006", "H3", "TV-3", "C2", "CR-3",
                      (base).isoformat(), view_seconds=9999),
        # A skipped impression: clean row, but below the exposure floor,
        # so it can never attribute a conversion.
        CTVImpression("imp-007", "H1", "TV-1", "C1", "CR-1",
                      (base + timedelta(hours=1)).isoformat(), view_seconds=2),
    ]
    conversions = [
        Conversion("conv-001", "H1", (base + timedelta(days=2)).isoformat(),
                   revenue=150.0),
        Conversion("conv-002", "H2", (base + timedelta(days=10)).isoformat(),
                   revenue=80.0),
        Conversion("conv-003", "H3", (base + timedelta(days=1)).isoformat(),
                   revenue=40.0),
    ]
    rng.random()  # keep the generator deterministic if more rows are added later
    return impressions, conversions
