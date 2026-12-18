"""Independent validation checks for marketing models.

Synthetic-data demo of MRM-style effective challenge: input-data quality,
benchmark/back-test outcomes, sensitivity sign checks, and a plain verdict.
No real bank, customer, or marketing data is used.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def data_quality_gate(df: pd.DataFrame, required: list[str]) -> dict:
    missing_cols = [c for c in required if c not in df.columns]
    present = [c for c in required if c in df.columns]
    nulls = int(df[present].isna().sum().sum()) if present else 0
    negatives = 0
    for c in present:
        if pd.api.types.is_numeric_dtype(df[c]):
            negatives += int((df[c] < 0).sum())
    passed = not missing_cols and nulls == 0 and negatives == 0
    return {"passed": passed, "missing_columns": missing_cols,
            "null_cells": nulls, "negative_cells": negatives, "rows": len(df)}


def outcomes_analysis(actual, predicted, benchmark) -> dict:
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    benchmark = np.asarray(benchmark, dtype=float)
    if not (len(actual) == len(predicted) == len(benchmark)) or len(actual) == 0:
        raise ValueError("actual, predicted, benchmark must be non-empty equal length")
    def mape(p):
        return float(np.mean(np.abs(actual - p) / np.abs(actual)))
    model_mape, bench_mape = mape(predicted), mape(benchmark)
    return {
        "n": len(actual),
        "bias_pct": round(float(np.mean((predicted - actual) / actual) * 100), 3),
        "model_mape": round(model_mape, 4),
        "benchmark_mape": round(bench_mape, 4),
        "beats_benchmark": bool(model_mape < bench_mape),
        "hit_rate_10pct": round(float(np.mean(np.abs(predicted-actual)/np.abs(actual) <= 0.10)), 3),
    }


def sensitivity_sign_check(base: float, bumped: dict[str, float],
                           expected_sign: dict[str, int]) -> dict:
    rows = {}
    for name, value in bumped.items():
        delta = float(value - base)
        sign = 1 if delta > 0 else (-1 if delta < 0 else 0)
        rows[name] = {"delta": round(delta, 4), "sign": sign,
                      "passed": sign == expected_sign[name]}
    return {"checks": rows, "passed": all(r["passed"] for r in rows.values())}


def validation_verdict(data_gate: dict, outcomes: dict, sensitivity: dict) -> dict:
    findings = []
    if not data_gate["passed"]:
        findings.append("Input data failed quality gate")
    if not outcomes["beats_benchmark"]:
        findings.append("Model does not beat benchmark on MAPE")
    if abs(outcomes["bias_pct"]) > 5:
        findings.append("Back-test bias above 5%")
    if not sensitivity["passed"]:
        findings.append("Sensitivity sign check failed")
    verdict = "PASS" if not findings else ("CONDITIONAL" if len(findings) == 1 else "FAIL")
    return {"verdict": verdict, "findings": findings}
