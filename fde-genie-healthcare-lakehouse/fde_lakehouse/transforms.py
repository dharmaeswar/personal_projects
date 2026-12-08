"""Bronze -> silver -> gold transforms (PySpark-style, local stand-in).

Production equivalent: PySpark DataFrame transforms inside Databricks
notebooks / jobs (dedup, joins, aggregations, data-quality expectations).
The local stand-in runs the same logic over lists of dicts so the
pipeline executes with no cluster. Every rule below names the Spark
operation it mirrors.
"""

VALID_POLICY_TYPES = {"Medicare Advantage", "Medicaid", "Commercial",
                      "Supplemental", "Dental"}
MAX_PAID_DATE = "2026-12-31"


def quarantine_reason(row):
    """Return a quarantine reason string, or None if the row is clean."""
    if row["premium"] is not None and row["premium"] < 0:
        return "negative_premium"
    if not (0.0 < row["commission_rate"] <= 0.20):
        return "commission_rate_out_of_range"
    if row["paid_date"] > MAX_PAID_DATE:
        return "paid_date_in_future"
    if row["policy_type"] not in VALID_POLICY_TYPES:
        return "unknown_policy_type"
    return None


def bronze_to_silver(commissions, agent_ids):
    """Dedup on commission_id (keep first, Spark dropDuplicates) and
    quarantine bad rows. Returns (clean_rows, quarantined_rows)."""
    seen = set()
    clean, quarantined = [], []
    for row in commissions:
        if row["commission_id"] in seen:
            quarantined.append({**row, "quarantine_reason": "duplicate_commission_id"})
            continue
        seen.add(row["commission_id"])
        reason = quarantine_reason(row)
        if reason:
            quarantined.append({**row, "quarantine_reason": reason})
            continue
        if row["agent_id"] not in agent_ids:
            quarantined.append({**row, "quarantine_reason": "unknown_agent_id"})
            continue
        clean.append(dict(row))
    return clean, quarantined


def silver_to_gold(clean, distribution):
    """Gold aggregates: commission by broker, by region, by month, and
    distribution target-vs-actual by region. Mirrors groupBy/agg."""
    by_broker = {}
    by_region = {}
    by_month = {}
    for row in clean:
        broker = by_broker.setdefault(row["broker_id"], {"broker_id": row["broker_id"],
                                                         "rows": 0, "total_premium": 0.0,
                                                         "total_commission": 0.0})
        broker["rows"] += 1
        broker["total_premium"] = round(broker["total_premium"] + row["premium"], 2)
        broker["total_commission"] = round(broker["total_commission"] + row["commission_amount"], 2)
        month = row["paid_date"][:7]
        m = by_month.setdefault(month, {"month": month, "rows": 0,
                                        "total_commission": 0.0})
        m["rows"] += 1
        m["total_commission"] = round(m["total_commission"] + row["commission_amount"], 2)
    for row in distribution:
        r = by_region.setdefault(row["region"], {"region": row["region"],
                                                 "target_premium": 0.0,
                                                 "actual_premium": 0.0})
        r["target_premium"] = round(r["target_premium"] + row["target_premium"], 2)
        r["actual_premium"] = round(r["actual_premium"] + row["actual_premium"], 2)
    for r in by_region.values():
        r["attainment"] = round(r["actual_premium"] / r["target_premium"], 4)
    return {
        "by_broker": sorted(by_broker.values(), key=lambda x: x["broker_id"]),
        "by_month": sorted(by_month.values(), key=lambda x: x["month"]),
        "by_region": sorted(by_region.values(), key=lambda x: x["region"]),
    }


def reconcile(bronze_count, clean_count, quarantined_count):
    """Row-count reconciliation: bronze must equal clean + quarantined."""
    return {
        "bronze": bronze_count,
        "clean": clean_count,
        "quarantined": quarantined_count,
        "pass": bronze_count == clean_count + quarantined_count,
    }
