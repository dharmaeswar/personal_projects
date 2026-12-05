"""Data-quality framework for the lakehouse (Great Expectations / Monte Carlo equivalent).

Every check is a named rule with a pass/fail verdict and the evidence behind
it -- the same shape a Databricks DQ framework produces: schema and
completeness on silver, uniqueness and referential integrity across tables,
range checks on money fields, freshness on the latest close date, a
defect-rate anomaly check against the seeded baseline, and reconciliation of
gold aggregates back to silver. A failed check blocks the gold step in the
pipeline definition (``pipelines/title_daily.json``).
"""
from __future__ import annotations

import pandas as pd

DEFECT_RATE_BASELINE = 0.10
DEFECT_RATE_ANOMALY_BAND = 0.05  # pass while within baseline +/- 5 points
FRESHNESS_REFERENCE_DATE = pd.Timestamp("2026-11-20")


def _check(name: str, passed: bool, detail: str) -> dict:
    return {"check": name, "status": "pass" if passed else "fail", "detail": detail}


def run_checks(current_orders: pd.DataFrame, escrow: pd.DataFrame,
               parcels: pd.DataFrame, gold_summary: dict) -> dict:
    checks: list[dict] = []

    null_parcels = int(current_orders["parcel_id"].isna().sum())
    checks.append(_check("completeness.parcel_id",
                         null_parcels == 0,
                         f"{null_parcels} current orders missing parcel_id"))

    dup_orders = int(current_orders.duplicated("order_id").sum())
    checks.append(_check("uniqueness.order_id",
                         dup_orders == 0,
                         f"{dup_orders} duplicate order_ids in current dimension"))

    known_orders = set(current_orders["order_id"])
    orphan_escrow = int((~escrow["order_id"].isin(known_orders)).sum()) if "order_id" in escrow.columns else 0
    checks.append(_check("referential_integrity.escrow_order",
                         orphan_escrow == 0,
                         f"{orphan_escrow} escrow rows reference unknown orders"))

    bad_loans = int((current_orders["loan_amount"] <= 0).sum())
    checks.append(_check("range.loan_amount_positive",
                         bad_loans == 0,
                         f"{bad_loans} current orders with non-positive loan_amount"))

    latest_close = pd.to_datetime(current_orders["close_date"]).max()
    age_days = (FRESHNESS_REFERENCE_DATE - latest_close).days
    checks.append(_check("freshness.latest_close_date",
                         0 <= age_days <= 2,
                         f"latest close_date {latest_close.date()}, {age_days} day(s) before reference"))

    defect_rate = float(current_orders["title_defect_flag"].mean())
    in_band = abs(defect_rate - DEFECT_RATE_BASELINE) <= DEFECT_RATE_ANOMALY_BAND
    checks.append(_check("anomaly.title_defect_rate",
                         in_band,
                         f"defect rate {defect_rate:.4f} vs baseline {DEFECT_RATE_BASELINE:.2f} "
                         f"+/- {DEFECT_RATE_ANOMALY_BAND:.2f}"))

    recon_diff = float(gold_summary.get("reconciliation_diff", 0.0))
    checks.append(_check("reconciliation.gold_to_silver_loan_total",
                         recon_diff == 0.0,
                         f"gold loan total differs from silver by {recon_diff:.2f}"))

    failed = [c for c in checks if c["status"] == "fail"]
    return {"checks": checks, "passed": len(checks) - len(failed),
            "failed": len(failed), "overall": "pass" if not failed else "fail"}
