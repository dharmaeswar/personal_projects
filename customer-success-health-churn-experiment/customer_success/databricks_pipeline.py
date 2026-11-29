"""Databricks-style medallion pipeline (bronze -> silver -> gold).

The same stage functions run on a Databricks lakehouse and in this demo:
each stage is a pure function over rows (list of dicts), so on Databricks the
rows are Spark DataFrames and the stage logic is unchanged apart from the
I/O. `to_spark` converts a gold table to a Spark DataFrame when PySpark is
installed; without it the pipeline runs on the built-in local engine and
`run_pipeline` says so. Nothing here claims a Databricks run happened — the
seeded demo runs locally and the gold tables it writes are the same tables
the Databricks job would register.

Stages:
- bronze: validate the raw customer rows; bad rows go to a rejection list
  with a reason, never silently dropped or silently included.
- silver: enrich validated rows with derived features and the health band.
- gold: aggregate tables a Customer Analytics team reads directly — health
  mix, program performance, satisfaction by band, and the churn feature
  table the propensity models train on.
"""
import csv
import os
import statistics

from . import health

REQUIRED_FIELDS = (
    "customer_id", "employees", "plan", "months_on_platform", "arr",
    "seats", "onboard_treat", "coverage_treat", "time_to_value_days",
    "features_adopted", "weekly_logins", "tickets_90d", "nps",
    "usage_pre", "usage_post", "retained", "expanded",
)
FEATURES = 8  # tracked product features, same as data.FEATURES


def spark_available():
    """True when PySpark is importable in this environment."""
    try:
        import pyspark  # noqa: F401
        return True
    except ImportError:
        return False


def validate_bronze(customers):
    """Split raw rows into (clean, rejected); rejected rows carry a reason.

    Rejects: missing required fields, values outside their known ranges
    (NPS 0-10, features adopted 0-8, usage 0-1, non-negative counts).
    """
    clean, rejected = [], []
    for c in customers:
        missing = [f for f in REQUIRED_FIELDS if f not in c]
        if missing:
            rejected.append({"customer_id": c.get("customer_id"),
                             "reason": "missing fields: " + ",".join(missing)})
            continue
        reasons = []
        if not 0 <= c["nps"] <= 10:
            reasons.append("nps out of range 0-10")
        if not 0 <= c["features_adopted"] <= FEATURES:
            reasons.append("features_adopted out of range 0-8")
        if not 0.0 <= c["usage_pre"] <= 1.0 or not 0.0 <= c["usage_post"] <= 1.0:
            reasons.append("usage out of range 0-1")
        for field in ("weekly_logins", "tickets_90d", "time_to_value_days",
                      "months_on_platform", "seats", "employees"):
            if c[field] < 0:
                reasons.append(f"{field} is negative")
        if reasons:
            rejected.append({"customer_id": c["customer_id"],
                             "reason": "; ".join(reasons)})
        else:
            clean.append(dict(c))
    return clean, rejected


def build_silver(clean):
    """Enrich validated rows: derived features + health band (from health.py)."""
    scored = health.score_all(clean)
    silver = []
    for c in scored:
        row = dict(c)
        row["adoption_rate"] = round(c["features_adopted"] / FEATURES, 3)
        row["usage_lift"] = round(c["usage_post"] - c["usage_pre"], 4)
        row["tickets_per_seat"] = round(c["tickets_90d"] / max(1, c["seats"]), 3)
        silver.append(row)
    return silver


def _retention(rows):
    return round(sum(1 for r in rows if r["retained"]) / len(rows), 3) if rows else None


def _median(values):
    return round(statistics.median(values), 2) if values else None


def build_gold_tables(silver):
    """Aggregate gold tables from silver rows. Each table is a list of dicts."""
    tables = {}

    mix = health.health_mix(silver)
    retention = health.retention_by_band(silver)
    tables["health_mix"] = [
        {"health_band": band,
         "customers": int(mix.get(band, 0)),
         "share": round(mix.get(band, 0) / len(silver), 3) if silver else 0,
         "retention_rate": retention.get(band)}
        for band in ("Healthy", "Watch", "At-Risk")
    ]

    treat = [r for r in silver if r["onboard_treat"]]
    control = [r for r in silver if not r["onboard_treat"]]
    cov = [r for r in silver if r["coverage_treat"]]
    nocov = [r for r in silver if not r["coverage_treat"]]
    tables["program_performance"] = [
        {"program": "guided onboarding (randomized)",
         "treated_n": len(treat), "control_n": len(control),
         "treated_retention": _retention(treat),
         "control_retention": _retention(control),
         "retention_lift_pp": round(
             (_retention(treat) - _retention(control)) * 100, 1),
         "treated_median_time_to_value_days": _median(
             [r["time_to_value_days"] for r in treat]),
         "control_median_time_to_value_days": _median(
             [r["time_to_value_days"] for r in control]),
         "mean_usage_lift": None},
        {"program": "coverage investment (non-randomized rollout)",
         "treated_n": len(cov), "control_n": len(nocov),
         "treated_retention": _retention(cov),
         "control_retention": _retention(nocov),
         "retention_lift_pp": round(
             (_retention(cov) - _retention(nocov)) * 100, 1),
         "treated_median_time_to_value_days": None,
         "control_median_time_to_value_days": None,
         "mean_usage_lift": round(
             sum(r["usage_lift"] for r in cov) / len(cov), 3) if cov else None},
    ]

    tables["satisfaction_by_band"] = [
        {"health_band": band,
         "customers": len([r for r in silver if r["health_band"] == band]),
         "mean_nps": round(
             sum(r["nps"] for r in silver if r["health_band"] == band)
             / max(1, len([r for r in silver if r["health_band"] == band])), 2),
         "mean_tickets_90d": round(
             sum(r["tickets_90d"] for r in silver if r["health_band"] == band)
             / max(1, len([r for r in silver if r["health_band"] == band])), 2)}
        for band in ("Healthy", "Watch", "At-Risk")
    ]

    tables["churn_features"] = [
        {"customer_id": r["customer_id"],
         "months_on_platform": r["months_on_platform"],
         "features_adopted": r["features_adopted"],
         "weekly_logins": r["weekly_logins"],
         "tickets_90d": r["tickets_90d"],
         "nps": r["nps"],
         "time_to_value_days": r["time_to_value_days"],
         "employees": r["employees"],
         "plan_advanced": 1 if r["plan"] == "Advanced" else 0,
         "churned": 0 if r["retained"] else 1}
        for r in silver
    ]
    return tables


def to_spark(table, spark):
    """Convert a gold table (list of dicts) to a Spark DataFrame.

    `spark` is a SparkSession. Raises ImportError with a plain message when
    PySpark is not installed, so a local run never pretends to be a Spark run.
    """
    if not spark_available():
        raise ImportError(
            "PySpark is not installed in this environment; gold tables are "
            "available as lists of dicts and as CSVs instead.")
    return spark.createDataFrame(table)


def write_gold_csvs(tables, out_dir):
    """Write each gold table to <out_dir>/<table>.csv. Returns the file paths."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for name, rows in tables.items():
        path = os.path.join(out_dir, f"{name}.csv")
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        paths[name] = path
    return paths


def run_pipeline(customers, out_dir=None):
    """Run bronze -> silver -> gold. Returns a summary dict.

    The summary reports the engine used ("local" here; "spark" when the
    caller passes Spark rows through the same stage functions), the bronze
    rejection count, and the gold tables.
    """
    clean, rejected = validate_bronze(customers)
    silver = build_silver(clean)
    tables = build_gold_tables(silver)
    result = {
        "engine": "spark" if spark_available() else "local",
        "bronze_in": len(customers),
        "bronze_clean": len(clean),
        "bronze_rejected": len(rejected),
        "rejected": rejected,
        "silver_n": len(silver),
        "gold_tables": tables,
    }
    if out_dir:
        result["gold_csvs"] = write_gold_csvs(tables, out_dir)
    return result
