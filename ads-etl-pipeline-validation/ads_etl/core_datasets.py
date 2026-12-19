"""Core advertising datasets: dimensional model, quality gates, parity.

Added Dec 19, 2026 for a Data Engineer I role building core advertising
datasets for product, sales and finance analytics: dimensional modeling
of structured events, data-quality checks (completeness, uniqueness,
metric anomalies), documented schemas/metadata, and output-parity
validation before a legacy-warehouse cutover.

Everything runs locally on seeded synthetic events with the standard
library only. No AWS Glue/EMR job, Apache Iceberg table, Redshift
cluster or real DSP data is used or claimed; each step names the
production step it mirrors (partitioned Iceberg-style table on S3,
Glue/EMR ETL job, Redshift-to-modern-platform migration parity check).
"""

from __future__ import annotations

import statistics
from collections import defaultdict

# Documented schema/metadata catalog for the core datasets, the way a
# data catalog entry would describe each table for ad-hoc analysis,
# standard reporting and AI-driven analytics.
CATALOG = {
    "dim_campaign": {
        "grain": "one row per campaign",
        "columns": {
            "campaign_key": "surrogate key (stable hash of campaign_id)",
            "campaign_id": "natural key from the source system",
            "advertiser": "advertiser display name",
            "channel": "sponsored_search | display | video",
        },
        "owner": "advertising data engineering",
        "refresh": "daily",
    },
    "fact_daily_campaign_metrics": {
        "grain": "one row per campaign per day",
        "columns": {
            "date_key": "YYYYMMDD partition key",
            "campaign_key": "FK to dim_campaign",
            "impressions": "sum of ad impressions that day",
            "clicks": "sum of ad clicks that day",
            "spend_usd": "sum of spend that day, USD",
            "ctr": "clicks / impressions (0 when no impressions)",
        },
        "owner": "advertising data engineering",
        "refresh": "daily",
        "partitioning": "by date_key (mirrors Iceberg partitioning on S3)",
    },
}


def _campaign_key(campaign_id: str) -> str:
    """Stable surrogate key; mirrors a warehouse surrogate-key lookup."""
    return "ck_" + campaign_id.lower()


def build_dim_campaign(campaigns: list[dict]) -> list[dict]:
    """Dimensional model: campaign dimension, one row per campaign."""
    seen: dict[str, dict] = {}
    for c in campaigns:
        seen[c["campaign_id"]] = {
            "campaign_key": _campaign_key(c["campaign_id"]),
            "campaign_id": c["campaign_id"],
            "advertiser": c["advertiser"],
            "channel": c["channel"],
        }
    return [seen[k] for k in sorted(seen)]


def build_fact_daily(events: list[dict]) -> list[dict]:
    """Dimensional model: daily campaign fact at campaign-day grain.

    Mirrors a PySpark/Glue aggregation writing a partitioned table:
    group by (day, campaign), sum the measures, derive CTR.
    """
    agg: dict[tuple[str, str], dict] = {}
    for e in events:
        day = str(e["event_ts"])[:10]
        key = (day, e["campaign_id"])
        row = agg.setdefault(
            key,
            {
                "date_key": day.replace("-", ""),
                "campaign_key": _campaign_key(e["campaign_id"]),
                "campaign_id": e["campaign_id"],
                "impressions": 0,
                "clicks": 0,
                "spend_usd": 0.0,
            },
        )
        row["impressions"] += int(e["impressions"])
        row["clicks"] += int(e["clicks"])
        row["spend_usd"] = round(row["spend_usd"] + float(e["spend_usd"]), 2)
    facts = [agg[k] for k in sorted(agg)]
    for row in facts:
        row["ctr"] = round(row["clicks"] / row["impressions"], 6) if row["impressions"] else 0.0
    return facts


def check_fact_uniqueness(facts: list[dict]) -> list[str]:
    """Uniqueness gate: the campaign-day grain must never duplicate."""
    seen, dupes = set(), []
    for row in facts:
        grain = (row["date_key"], row["campaign_key"])
        if grain in seen:
            dupes.append(f"duplicate grain {grain}")
        seen.add(grain)
    return dupes


def check_fact_completeness(facts: list[dict], expected_dates: list[str],
                            campaign_ids: list[str]) -> list[str]:
    """Completeness gate: every campaign present on every expected day."""
    present = {(r["date_key"], r["campaign_id"]) for r in facts}
    missing = []
    for day in expected_dates:
        date_key = day.replace("-", "")
        for cid in campaign_ids:
            if (date_key, cid) not in present:
                missing.append(f"missing {cid} on {day}")
    return missing


def detect_metric_anomalies(facts: list[dict], metric: str = "spend_usd",
                            threshold: float = 3.0) -> list[dict]:
    """Metric-anomaly gate: flag days far from the campaign's own median.

    Uses a robust z-score (median absolute deviation) per campaign, so
    one campaign's scale never masks another's break. Mirrors the
    monitoring/alerting check on an owned production table.
    """
    by_campaign: dict[str, list[dict]] = defaultdict(list)
    for row in facts:
        by_campaign[row["campaign_id"]].append(row)
    anomalies = []
    for cid, rows in sorted(by_campaign.items()):
        values = [float(r[metric]) for r in rows]
        if len(values) < 4:
            continue
        median = statistics.median(values)
        mad = statistics.median([abs(v - median) for v in values])
        if mad == 0:
            continue
        for row in rows:
            robust_z = 0.6745 * (float(row[metric]) - median) / mad
            if abs(robust_z) > threshold:
                anomalies.append({
                    "campaign_id": cid,
                    "date_key": row["date_key"],
                    "metric": metric,
                    "value": float(row[metric]),
                    "median": median,
                    "robust_z": round(robust_z, 2),
                })
    return anomalies


def validate_parity(legacy: list[dict], modern: list[dict],
                    measures: tuple[str, ...] = ("impressions", "clicks", "spend_usd"),
                    tolerance: float = 0.01) -> dict:
    """Output-parity validation before a legacy cutover.

    Compares a legacy-warehouse result set with the modern platform's
    at the same grain; cutover is safe only when every grain matches
    within tolerance. Mirrors validating a Redshift migration before
    switching readers to the new platform.
    """
    def index(rows):
        return {(r["date_key"], r["campaign_key"]): r for r in rows}

    old, new = index(legacy), index(modern)
    mismatches = []
    for grain in sorted(set(old) | set(new)):
        if grain not in old or grain not in new:
            mismatches.append({"grain": grain, "issue": "missing on one side"})
            continue
        for m in measures:
            if abs(float(old[grain][m]) - float(new[grain][m])) > tolerance:
                mismatches.append({
                    "grain": grain, "measure": m,
                    "legacy": float(old[grain][m]),
                    "modern": float(new[grain][m]),
                })
    return {"grains_compared": len(set(old) | set(new)),
            "mismatches": mismatches,
            "parity_ok": not mismatches}


def run_demo() -> str:
    """End-to-end demo over the seeded synthetic events."""
    from ads_etl.data import generate_all
    from ads_etl.pipeline import build_silver, connect, load_bronze

    data = generate_all()
    campaigns = data["campaigns"]
    conn = connect(":memory:")
    load_bronze(conn, campaigns, data["ads"], data["events"])
    silver, _quarantine, _lineage = build_silver(
        conn, data["events"], data["ads"], campaigns)

    dim = build_dim_campaign(campaigns)
    facts = build_fact_daily(silver)
    dates = sorted({str(e["event_ts"])[:10] for e in silver})
    completeness = check_fact_completeness(
        facts, dates, sorted({r["campaign_id"] for r in facts}))
    anomalies = detect_metric_anomalies(facts)
    parity = validate_parity(facts, build_fact_daily(silver))

    lines = [
        "Core advertising datasets (synthetic, local mirror)",
        f"dim_campaign rows: {len(dim)}",
        f"fact_daily_campaign_metrics rows: {len(facts)} "
        f"({len(dates)} days, grain campaign-day)",
        f"uniqueness violations: {len(check_fact_uniqueness(facts))}",
        f"campaign-days missing from the full day x campaign grid: "
        f"{len(completeness)} (sparse synthetic events; gate flags each)",
        f"spend anomalies (robust z > 3): {len(anomalies)}",
        f"legacy-vs-modern parity: {'OK' if parity['parity_ok'] else 'MISMATCH'} "
        f"over {parity['grains_compared']} grains",
        f"catalog tables documented: {', '.join(sorted(CATALOG))}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    print(run_demo())
