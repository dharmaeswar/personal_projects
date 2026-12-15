"""Stakeholder data-science reporting + process optimization (Dec 2026).

Built for a payments Data Scientist role: complex analysis turned into a
stakeholder-ready readout, and the data process itself measured and
optimized. One pass over the raw extract produces the quality gate, the
auditable clean, weekly trend with anomaly flags, segment comparisons with
uncertainty, and plain-language summary lines a non-technical stakeholder
can act on. Process metrics (clean rate, quarantine share, rows removed by
reason) show where the pipeline loses data so the process can be fixed at
the source instead of cleaned downstream every run.

All data is synthetic and seeded (see payments_ds.generate_payments).
"""

from __future__ import annotations

import math

import pandas as pd

from fraud_validation.payments_ds import (
    clean_payments,
    data_quality_report,
    generate_payments,
    segment_report,
    two_proportion_ztest,
)


def weekly_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Fraud rate and volume by week (day // 7) on the clean frame."""
    out = df.assign(week=df["day"] // 7)
    g = out.groupby("week").agg(
        txns=("txn_id", "count"), fraud=("is_fraud", "sum"),
        amount=("amount", "sum"),
    ).reset_index()
    g["fraud_rate"] = g["fraud"] / g["txns"]
    return g


def flag_anomalous_weeks(trend: pd.DataFrame, z_thresh: float = 2.0) -> list[dict]:
    """Weeks whose fraud rate is >z_thresh binomial SEs from the overall rate."""
    total, fraud = int(trend["txns"].sum()), int(trend["fraud"].sum())
    if total == 0:
        return []
    p = fraud / total
    flags = []
    for row in trend.itertuples():
        se = math.sqrt(p * (1 - p) / row.txns) if row.txns else 0.0
        z = (row.fraud_rate - p) / se if se else 0.0
        if abs(z) >= z_thresh:
            flags.append({"week": int(row.week), "fraud_rate": float(row.fraud_rate),
                          "overall_rate": float(p), "z": float(z)})
    return flags


def process_metrics(raw: pd.DataFrame, clean: pd.DataFrame, log: dict) -> dict:
    """Where the data process loses rows, so it can be optimized at source."""
    rows_in = int(len(raw))
    removed = rows_in - int(len(clean))
    return {
        "rows_in": rows_in,
        "rows_out": int(len(clean)),
        "clean_rate": float(len(clean) / rows_in) if rows_in else 0.0,
        "removed_total": removed,
        "removed_duplicates": int(log.get("dropped_duplicates", 0)),
        "removed_invalid": int(log.get("dropped_invalid", 0)),
        "duplicate_share_of_removed": (
            float(log.get("dropped_duplicates", 0) / removed) if removed else 0.0
        ),
        "nulls_remaining": int(clean.isna().sum().sum()),
    }


def stakeholder_summary(report: dict) -> list[str]:
    """Plain-language lines for a stakeholder readout (no jargon, numbers kept)."""
    pm, seg = report["process"], report["channel_segments"]
    worst = max(seg, key=lambda s: s["fraud_rate"])
    best = min(seg, key=lambda s: s["fraud_rate"])
    lines = [
        f"Analyzed {pm['rows_out']:,} clean payments "
        f"({pm['clean_rate']:.2%} of {pm['rows_in']:,} raw rows passed quality checks).",
        f"Highest fraud rate: {worst['segment']} at {worst['fraud_rate']:.2%}; "
        f"lowest: {best['segment']} at {best['fraud_rate']:.2%}.",
    ]
    cmp_ = report["segment_comparison"]
    verdict = "a real difference" if cmp_["p_value"] < 0.05 else "not statistically clear"
    lines.append(
        f"{cmp_['a']} vs {cmp_['b']} fraud rates differ by "
        f"{abs(cmp_['diff']) * 100:.2f} points (p={cmp_['p_value']:.3f}) — {verdict}."
    )
    if report["anomalous_weeks"]:
        weeks = ", ".join(str(a["week"]) for a in report["anomalous_weeks"])
        lines.append(f"Weeks needing a closer look (rate far from average): {weeks}.")
    else:
        lines.append("No week stood out from the overall fraud rate.")
    if pm["removed_total"]:
        lines.append(
            f"Process fix candidate: {pm['removed_total']} rows removed "
            f"({pm['removed_duplicates']} duplicates, {pm['removed_invalid']} invalid) "
            "— fixing these at source removes the downstream cleaning step."
        )
    return lines


def stakeholder_ds_report(n: int = 30_000, seed: int = 20261211) -> dict:
    """One-pass end-to-end report: quality -> clean -> trend/segments -> summary."""
    raw = generate_payments(n=n, seed=seed)
    quality = data_quality_report(raw)
    clean, log = clean_payments(raw)
    trend = weekly_trend(clean)
    channels = segment_report(clean, by="channel")
    seg = [
        {"segment": str(r.segment), "txns": int(r.txns),
         "fraud": int(round(r.fraud_rate * r.txns)),
         "fraud_rate": float(r.fraud_rate),
         "ci_low": float(r.ci_low), "ci_high": float(r.ci_high)}
        for r in channels.itertuples()
    ]
    by_name = {s["segment"]: s for s in seg}
    a, b = by_name["pay_later"], by_name["wallet"]
    test = two_proportion_ztest(a["fraud"], a["txns"], b["fraud"], b["txns"])
    report = {
        "quality": quality,
        "clean_log": log,
        "process": process_metrics(raw, clean, log),
        "weekly_trend": [
            {"week": int(r.week), "txns": int(r.txns), "fraud_rate": float(r.fraud_rate)}
            for r in trend.itertuples()
        ],
        "anomalous_weeks": flag_anomalous_weeks(trend),
        "channel_segments": seg,
        "segment_comparison": {
            "a": "pay_later", "b": "wallet",
            "diff": float(a["fraud_rate"] - b["fraud_rate"]),
            "p_value": float(test["p_value"]),
        },
    }
    report["summary_lines"] = stakeholder_summary(report)
    return report
