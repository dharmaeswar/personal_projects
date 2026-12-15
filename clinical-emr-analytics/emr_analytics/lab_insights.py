"""Lab-result insights for associate data-science workflows (synthetic data).

Cleans laboratory result rows, runs a two-proportion hypothesis test on
abnormal-result rates, fits a small logistic-style predictive score from
scratch, and emits dashboard-ready aggregates. Pure standard library so the
module runs anywhere; no real patient data is used or claimed.
"""
from __future__ import annotations

import math
from statistics import mean, median

REFERENCE_RANGES = {"A1C": (4.0, 5.6), "LDL": (0.0, 99.0), "HGB": (12.0, 17.5)}


def clean_lab_rows(rows):
    """Return (clean, quarantined) splitting rows on basic validity rules."""
    clean, quarantined = [], []
    for row in rows:
        reasons = []
        test = str(row.get("test", "")).strip().upper()
        if test not in REFERENCE_RANGES:
            reasons.append("unknown_test")
        try:
            value = float(row.get("value"))
        except (TypeError, ValueError):
            value, reasons = None, reasons + ["non_numeric_value"]
        if value is not None and value < 0:
            reasons.append("negative_value")
        if not row.get("site"):
            reasons.append("missing_site")
        if reasons:
            quarantined.append({**row, "reasons": reasons})
        else:
            low, high = REFERENCE_RANGES[test]
            clean.append({**row, "test": test, "value": value,
                          "abnormal": value < low or value > high})
    return clean, quarantined


def abnormal_rate(rows):
    return round(sum(r["abnormal"] for r in rows) / len(rows), 4) if rows else 0.0


def two_proportion_ztest(a, b):
    """Z-test comparing abnormal rates between two row groups."""
    if not a or not b:
        return {"z": 0.0, "p_value": 1.0, "significant": False}
    pa, pb = abnormal_rate(a), abnormal_rate(b)
    pooled = (sum(r["abnormal"] for r in a) + sum(r["abnormal"] for r in b)) / (len(a) + len(b))
    se = math.sqrt(pooled * (1 - pooled) * (1 / len(a) + 1 / len(b))) or 1e-9
    z = (pa - pb) / se
    p = math.erfc(abs(z) / math.sqrt(2))
    return {"z": round(z, 4), "p_value": round(p, 6), "significant": p < 0.05,
            "rate_a": pa, "rate_b": pb}


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def fit_abnormal_score(rows, epochs=300, lr=0.1):
    """Logistic regression on standardized value + age, from scratch."""
    feats = [(r["value"], float(r.get("age", 50))) for r in rows]
    labels = [1.0 if r["abnormal"] else 0.0 for r in rows]
    if not rows:
        return {"weights": [0.0, 0.0], "bias": 0.0, "accuracy": 0.0}
    mus = [mean(f[i] for f in feats) for i in range(2)]
    sds = [math.sqrt(mean([(f[i] - mus[i]) ** 2 for f in feats])) or 1.0 for i in range(2)]
    X = [[(f[i] - mus[i]) / sds[i] for i in range(2)] for f in feats]
    w, bias = [0.0, 0.0], 0.0
    for _ in range(epochs):
        gw, gb = [0.0, 0.0], 0.0
        for x, y in zip(X, labels):
            err = _sigmoid(w[0] * x[0] + w[1] * x[1] + bias) - y
            gw[0] += err * x[0]; gw[1] += err * x[1]; gb += err
        w = [w[i] - lr * gw[i] / len(X) for i in range(2)]
        bias -= lr * gb / len(X)
    correct = sum((_sigmoid(w[0] * x[0] + w[1] * x[1] + bias) >= 0.5) == bool(y)
                  for x, y in zip(X, labels))
    return {"weights": [round(v, 4) for v in w], "bias": round(bias, 4),
            "means": mus, "sds": sds, "accuracy": round(correct / len(X), 4)}


def dashboard_summary(rows):
    """Aggregates shaped for a Tableau/Power BI-style dashboard feed."""
    by_test = {}
    for test in sorted({r["test"] for r in rows}):
        group = [r for r in rows if r["test"] == test]
        by_test[test] = {"n": len(group), "abnormal_rate": abnormal_rate(group),
                         "median_value": median([r["value"] for r in group])}
    by_site = {site: abnormal_rate([r for r in rows if r["site"] == site])
               for site in sorted({r["site"] for r in rows})}
    return {"total": len(rows), "overall_abnormal_rate": abnormal_rate(rows),
            "by_test": by_test, "abnormal_rate_by_site": by_site}


def run_lab_insights(rows):
    clean, quarantined = clean_lab_rows(rows)
    sites = sorted({r["site"] for r in clean})
    comparison = (two_proportion_ztest([r for r in clean if r["site"] == sites[0]],
                                       [r for r in clean if r["site"] == sites[1]])
                  if len(sites) >= 2 else None)
    return {"clean": len(clean), "quarantined": len(quarantined),
            "dashboard": dashboard_summary(clean),
            "site_comparison": comparison,
            "model": fit_abnormal_score(clean)}
