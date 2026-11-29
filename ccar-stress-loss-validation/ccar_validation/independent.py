"""Independent validation of the retail credit-loss forecasting model.

Mirrors the responsibilities in the U.S. Bank Quantitative Model Analyst —
Retail Credit Modeling posting (Req 2026-0034108-1): independent validation
of CCAR and CECL retail credit-loss forecasting models, covering conceptual
soundness, reasonableness of assumptions, reliability of data, appropriateness
of performance metrics, effectiveness of model monitoring, adequacy of
implementation testing, benchmarking, sensitivity analysis, and outcome
analysis — with every check logged as a finding with a severity rating.

All data is synthetic and seeded. No real borrower, bank, or regulatory
data is used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.preprocessing import StandardScaler

from ccar_validation.backtest import compute_metrics
from ccar_validation.monitoring import drift_report
from ccar_validation.retail import (
    BASE_FEATURES,
    SEGMENTS,
    RetailChampionModel,
    annual_default_probability,
    generate_retail_portfolio,
)

# Economic priors for the sign of each driver on default probability.
PRIOR_SIGNS = {
    "unemployment_rate": +1,
    "gdp_growth": -1,
    "hpi_growth": -1,
    "ltv": +1,
    "fico_score": -1,
}

# PSI bands used by the monitoring-effectiveness check.
PSI_WATCH = 0.10
PSI_MATERIAL = 0.25

# Implementation replication: the fitted champion is an estimated model, not
# the data-generating process, so a tolerance is used rather than exact
# equality. 0.05 (5pp of loss rate) is the documented tolerance.
REPLICATION_TOLERANCE = 0.05


def _median_row(reference_df: pd.DataFrame) -> pd.DataFrame:
    """One-row frame with every base feature at its median value."""
    medians = reference_df[BASE_FEATURES].median(numeric_only=True)
    row = {col: float(medians[col]) for col in BASE_FEATURES}
    return pd.DataFrame([row])


def conceptual_soundness(
    model: RetailChampionModel, reference_df: pd.DataFrame
) -> pd.DataFrame:
    """Monotonicity checks: the forecast must move the right way when one
    driver moves and everything else is held at its median.

    FICO up -> loss down; LTV up -> loss up; unemployment up -> loss up.
    Checked per segment.
    """
    checks = [
        ("fico_score", 550.0, 800.0, -1),
        ("ltv", 40.0, 95.0, +1),
        ("unemployment_rate", 3.0, 11.0, +1),
    ]
    rows = []
    for seg in SEGMENTS:
        for feature, low, high, expected in checks:
            forecasts = []
            for value in (low, high):
                frame = pd.concat([_median_row(reference_df)] * 2, ignore_index=True)
                frame[feature] = [low, high]
                frame["segment"] = seg
                forecasts.append(float(model.predict(frame)[0 if value == low else 1]))
            direction = int(np.sign(forecasts[1] - forecasts[0])) if forecasts[1] != forecasts[0] else 0
            rows.append(
                {
                    "segment": seg,
                    "feature": feature,
                    "forecast_at_low": forecasts[0],
                    "forecast_at_high": forecasts[1],
                    "expected_direction": "up" if expected > 0 else "down",
                    "observed_direction": "up" if direction > 0 else "down" if direction < 0 else "flat",
                    "pass": bool(direction == expected),
                }
            )
    return pd.DataFrame(rows)


def assumption_signs(train_df: pd.DataFrame) -> pd.DataFrame:
    """Reasonableness of assumptions: fit a plain logistic regression of
    default on each segment's drivers and check the coefficient signs match
    economic priors (unemployment +, GDP -, HPI -, LTV +, FICO -).
    """
    drivers = list(PRIOR_SIGNS)
    rows = []
    for seg in SEGMENTS:
        sub = train_df[train_df["segment"] == seg]
        x = StandardScaler().fit_transform(sub[drivers].to_numpy(dtype=float))
        fit = LogisticRegression(max_iter=1000, C=1.0).fit(x, sub["defaulted"].to_numpy())
        for i, driver in enumerate(drivers):
            observed = int(np.sign(fit.coef_[0][i])) if fit.coef_[0][i] != 0 else 0
            rows.append(
                {
                    "segment": seg,
                    "driver": driver,
                    "coefficient": float(fit.coef_[0][i]),
                    "expected_sign": "+" if PRIOR_SIGNS[driver] > 0 else "-",
                    "observed_sign": "+" if observed > 0 else "-" if observed < 0 else "0",
                    "pass": bool(observed == PRIOR_SIGNS[driver]),
                }
            )
    return pd.DataFrame(rows)


def data_reliability(df: pd.DataFrame) -> pd.DataFrame:
    """Reliability of the validation data: missing values, duplicate loan
    ids, and out-of-range values for the fields the model consumes.
    """
    checks = [
        ("missing_values", int(df[BASE_FEATURES + ["observed_loss_rate"]].isna().sum().sum())),
        ("duplicate_loan_ids", int(df["loan_id"].duplicated().sum())),
        ("fico_out_of_range_300_850", int(((df["fico_score"] < 300) | (df["fico_score"] > 850)).sum())),
        ("ltv_out_of_range_0_150", int(((df["ltv"] < 0) | (df["ltv"] > 150)).sum())),
        ("months_on_book_negative", int((df["months_on_book"] < 0).sum())),
        ("negative_loan_balance", int((df["loan_balance"] < 0).sum())),
        ("loss_rate_out_of_range_0_1", int(((df["observed_loss_rate"] < 0) | (df["observed_loss_rate"] > 1)).sum())),
    ]
    return pd.DataFrame(
        [
            {"check": name, "count": count, "pass": bool(count == 0)}
            for name, count in checks
        ]
    )


def performance_by_segment(model, test: pd.DataFrame) -> pd.DataFrame:
    """Appropriateness of performance metrics: bias / MAE / RMSE / hit rate
    per segment, with a ±2pp hit-rate tolerance.
    """
    forecast = model.predict(test)
    rows = []
    for seg in SEGMENTS:
        mask = (test["segment"] == seg).to_numpy()
        actual = test.loc[mask, "observed_loss_rate"].to_numpy()
        metrics = compute_metrics(actual, forecast[mask], tolerance=0.02)
        rows.append(
            {
                "segment": seg,
                "n": int(mask.sum()),
                "bias": metrics["bias"],
                "mae": metrics["mae"],
                "rmse": metrics["rmse"],
                "hit_rate": metrics["hit_rate"],
            }
        )
    return pd.DataFrame(rows)


def implementation_replication(model, df: pd.DataFrame) -> dict:
    """Adequacy of implementation testing: independently re-implement the
    champion's scoring pipeline from its stored parameters — standardise
    the features, apply the logistic coefficients and intercept, apply the
    sigmoid, multiply by the per-segment severity — and compare it with
    the model's own predict output on the same loans. A gap here means the
    implementation does not reproduce its own intended calculation.
    The known data-generating process is reported alongside as a diagnostic
    (mean abs diff vs the true default probability x segment LGD), not as
    the pass criterion, because a fitted model is an estimate, not the DGP.
    """
    from ccar_validation.retail import SEGMENT_LGD, _feature_matrix

    x = model.scaler.transform(_feature_matrix(df))
    logits = x @ model.model.coef_[0] + model.model.intercept_[0]
    prob = 1.0 / (1.0 + np.exp(-logits))
    severity = df["segment"].map(model.severity).to_numpy(dtype=float)
    reimplemented = np.clip(prob * severity, 0.0, 1.0)
    predicted = model.predict(df)
    diff = np.abs(predicted - reimplemented)
    expected = annual_default_probability(df) * df["segment"].map(SEGMENT_LGD).to_numpy(dtype=float)
    dgp_diff = np.abs(predicted - expected)
    return {
        "n": int(len(df)),
        "mean_abs_diff": float(np.mean(diff)),
        "max_abs_diff": float(np.max(diff)),
        "tolerance": REPLICATION_TOLERANCE,
        "pass": bool(float(np.max(diff)) <= REPLICATION_TOLERANCE),
        "dgp_mean_abs_diff": float(np.mean(dgp_diff)),
    }


def benchmark_comparison(model, train: pd.DataFrame, test: pd.DataFrame) -> pd.DataFrame:
    """Benchmarking: champion vs a challenger (linear regression directly on
    the observed loss rate) vs a benchmark (segment historical mean loss
    rate), per segment, on MAE.
    """
    forecast = model.predict(test)
    challenger = LinearRegression()
    x_train = pd.get_dummies(train[BASE_FEATURES + ["segment"]], columns=["segment"], drop_first=False)
    x_test = pd.get_dummies(test[BASE_FEATURES + ["segment"]], columns=["segment"], drop_first=False)
    x_test = x_test.reindex(columns=x_train.columns, fill_value=0)
    challenger.fit(x_train.to_numpy(dtype=float), train["observed_loss_rate"].to_numpy())
    challenger_pred = np.clip(challenger.predict(x_test.to_numpy(dtype=float)), 0.0, 1.0)
    rows = []
    for seg in SEGMENTS:
        mask = (test["segment"] == seg).to_numpy()
        actual = test.loc[mask, "observed_loss_rate"].to_numpy()
        benchmark = float(train.loc[train["segment"] == seg, "observed_loss_rate"].mean())
        rows.append(
            {
                "segment": seg,
                "champion_mae": float(np.mean(np.abs(forecast[mask] - actual))),
                "challenger_mae": float(np.mean(np.abs(challenger_pred[mask] - actual))),
                "benchmark_mae": float(np.mean(np.abs(benchmark - actual))),
                "champion_beats_benchmark": bool(
                    np.mean(np.abs(forecast[mask] - actual)) < np.mean(np.abs(benchmark - actual))
                ),
            }
        )
    return pd.DataFrame(rows)


def macro_sensitivity(model, reference_df: pd.DataFrame) -> pd.DataFrame:
    """Sensitivity analysis: shock one macro driver at a time and check the
    forecast loss rate moves the right way. Uplift is reported in basis
    points of loss rate.
    """
    base = _median_row(reference_df)
    base = pd.concat([base] * len(SEGMENTS), ignore_index=True)
    base["segment"] = list(SEGMENTS)
    base_forecast = float(np.mean(model.predict(base)))
    shocks = [
        ("unemployment_rate", +2.0, +1),
        ("gdp_growth", -2.0, +1),
        ("hpi_growth", -10.0, +1),
        ("credit_spread", +100.0, +1),
    ]
    rows = []
    for feature, shock, expected in shocks:
        frame = base.copy()
        frame[feature] = frame[feature] + shock
        shocked = float(np.mean(model.predict(frame)))
        uplift_bps = (shocked - base_forecast) * 10_000.0
        direction = int(np.sign(uplift_bps)) if uplift_bps != 0 else 0
        rows.append(
            {
                "shock": f"{feature} {'+' if shock > 0 else ''}{shock:g}",
                "base_forecast": base_forecast,
                "shocked_forecast": shocked,
                "uplift_bps": uplift_bps,
                "expected_direction": "up" if expected > 0 else "down",
                "pass": bool(direction == expected),
            }
        )
    return pd.DataFrame(rows)


def monitoring_effectiveness(reference_df: pd.DataFrame, current_df: pd.DataFrame) -> pd.DataFrame:
    """Effectiveness of model monitoring: PSI per model input between the
    training reference and a later sample. PSI < 0.10 stable, 0.10–0.25
    watch, > 0.25 material shift that must be escalated.
    """
    report = drift_report(reference_df, current_df, BASE_FEATURES)

    def status(psi_value: float) -> str:
        if psi_value > PSI_MATERIAL:
            return "material shift"
        if psi_value > PSI_WATCH:
            return "watch"
        return "stable"

    report["status"] = report["psi"].map(status)
    return report


def collect_findings(
    soundness: pd.DataFrame,
    signs: pd.DataFrame,
    reliability: pd.DataFrame,
    replication: dict,
    benchmarks: pd.DataFrame,
    sensitivity: pd.DataFrame,
    monitoring: pd.DataFrame,
) -> pd.DataFrame:
    """Validation findings log: every failed check becomes a finding with a
    severity rating and an escalation note. Passing checks are logged as
    Pass so the review trail is complete.
    """
    findings: list[dict] = []

    def add(area: str, detail: str, severity: str, action: str) -> None:
        findings.append(
            {"area": area, "detail": detail, "severity": severity, "action": action}
        )

    for _, row in soundness.iterrows():
        if row["pass"]:
            add("Conceptual soundness", f"{row['segment']}: {row['feature']} moves {row['observed_direction']} as expected", "Pass", "None")
        else:
            add("Conceptual soundness", f"{row['segment']}: {row['feature']} moves {row['observed_direction']}, expected {row['expected_direction']}", "Finding", "Escalate to model owner; re-check driver transforms")

    for _, row in signs.iterrows():
        if row["pass"]:
            add("Assumption reasonableness", f"{row['segment']}: {row['driver']} sign {row['observed_sign']} matches prior", "Pass", "None")
        else:
            add("Assumption reasonableness", f"{row['segment']}: {row['driver']} sign {row['observed_sign']}, expected {row['expected_sign']}", "Finding", "Escalate to model owner; check for collinearity or data error")

    for _, row in reliability.iterrows():
        if row["pass"]:
            add("Data reliability", f"{row['check']}: 0 issues", "Pass", "None")
        else:
            add("Data reliability", f"{row['check']}: {row['count']} issues", "Material finding", "Escalate immediately; quarantine affected records before use")

    if replication["pass"]:
        add("Implementation testing", f"Independent replication max diff {replication['max_abs_diff']:.4f} within {replication['tolerance']}", "Pass", "None")
    else:
        add("Implementation testing", f"Independent replication max diff {replication['max_abs_diff']:.4f} exceeds {replication['tolerance']}", "Material finding", "Escalate immediately; halt use until implementation is reconciled")

    for _, row in benchmarks.iterrows():
        if row["champion_beats_benchmark"]:
            add("Benchmarking", f"{row['segment']}: champion MAE {row['champion_mae']:.4f} beats benchmark {row['benchmark_mae']:.4f}", "Pass", "None")
        else:
            add("Benchmarking", f"{row['segment']}: champion MAE {row['champion_mae']:.4f} does not beat benchmark {row['benchmark_mae']:.4f}", "Observation", "Ask model owner why the model adds no value in this segment")

    for _, row in sensitivity.iterrows():
        if row["pass"]:
            add("Sensitivity analysis", f"{row['shock']}: forecast moves {row['expected_direction']} ({row['uplift_bps']:+.0f} bps)", "Pass", "None")
        else:
            add("Sensitivity analysis", f"{row['shock']}: forecast does not move {row['expected_direction']} ({row['uplift_bps']:+.0f} bps)", "Finding", "Escalate to model owner; check shock transmission in the model")

    for _, row in monitoring.iterrows():
        if row["status"] == "stable":
            add("Model monitoring", f"{row['column']}: PSI {row['psi']:.3f} stable", "Pass", "None")
        elif row["status"] == "watch":
            add("Model monitoring", f"{row['column']}: PSI {row['psi']:.3f} watch", "Observation", "Add to next monitoring cycle; watch for further drift")
        else:
            add("Model monitoring", f"{row['column']}: PSI {row['psi']:.3f} material shift", "Finding", "Escalate to model owner; re-validate on current data")

    return pd.DataFrame(findings)


def build_independent_section(
    model,
    train: pd.DataFrame,
    test: pd.DataFrame,
    reference_df: pd.DataFrame,
    current_df: pd.DataFrame,
) -> str:
    """Plain-text report section for the independent validation of the
    retail credit-loss forecasting model.
    """
    soundness = conceptual_soundness(model, reference_df)
    signs = assumption_signs(train)
    reliability = data_reliability(test)
    performance = performance_by_segment(model, test)
    replication = implementation_replication(model, test)
    benchmarks = benchmark_comparison(model, train, test)
    sensitivity = macro_sensitivity(model, reference_df)
    monitoring = monitoring_effectiveness(reference_df, current_df)
    findings = collect_findings(
        soundness, signs, reliability, replication, benchmarks, sensitivity, monitoring
    )
    counts = findings["severity"].value_counts().to_dict()
    lines = [
        "INDEPENDENT VALIDATION — RETAIL CREDIT-LOSS FORECASTING MODEL",
        "Validates the retail loss forecaster the way the Retail Credit Loss",
        "Forecasting Model Validation team would: conceptual soundness,",
        "assumption reasonableness, data reliability, performance metrics,",
        "implementation testing, benchmarking, sensitivity and outcome",
        "analysis, and monitoring effectiveness. Findings carry a severity",
        "rating and an escalation action.",
        "",
        f"Findings: {counts.get('Pass', 0)} pass, "
        f"{counts.get('Observation', 0)} observations, "
        f"{counts.get('Finding', 0)} findings, "
        f"{counts.get('Material finding', 0)} material findings.",
        "",
        "Conceptual soundness (forecast must move the right way, others held at median):",
    ]
    for _, row in soundness.iterrows():
        lines.append(
            f"  {row['segment']:12s} {row['feature']:18s} {row['forecast_at_low']:.4f} -> "
            f"{row['forecast_at_high']:.4f} ({row['observed_direction']}, expected "
            f"{row['expected_direction']}) {'PASS' if row['pass'] else 'FAIL'}"
        )
    lines.append("")
    lines.append("Assumption reasonableness (coefficient sign vs economic prior):")
    for _, row in signs.iterrows():
        lines.append(
            f"  {row['segment']:12s} {row['driver']:18s} coef {row['coefficient']:+.3f} "
            f"sign {row['observed_sign']} (expected {row['expected_sign']}) "
            f"{'PASS' if row['pass'] else 'FAIL'}"
        )
    lines.append("")
    lines.append("Data reliability:")
    for _, row in reliability.iterrows():
        lines.append(f"  {row['check']:32s} {row['count']:>6d} issues {'PASS' if row['pass'] else 'FAIL'}")
    lines.append("")
    lines.append("Performance metrics per segment (hit rate within +/-2pp):")
    for _, row in performance.iterrows():
        lines.append(
            f"  {row['segment']:12s} n={row['n']:>5d} bias {row['bias']:+.4f} "
            f"MAE {row['mae']:.4f} RMSE {row['rmse']:.4f} hit {row['hit_rate']:.1%}"
        )
    lines.append("")
    lines.append(
        f"Implementation testing: independent re-implementation of the scoring"
        f" pipeline max abs diff {replication['max_abs_diff']:.2e} (tolerance "
        f"{replication['tolerance']}) {'PASS' if replication['pass'] else 'FAIL'}"
    )
    lines.append(
        f"  Diagnostic: mean abs diff vs the known data-generating process "
        f"{replication['dgp_mean_abs_diff']:.4f} (fitted model vs true process, informational)"
    )
    lines.append("")
    lines.append("Benchmarking (MAE per segment):")
    for _, row in benchmarks.iterrows():
        lines.append(
            f"  {row['segment']:12s} champion {row['champion_mae']:.4f} challenger "
            f"{row['challenger_mae']:.4f} benchmark {row['benchmark_mae']:.4f} "
            f"{'champion beats benchmark' if row['champion_beats_benchmark'] else 'champion does NOT beat benchmark'}"
        )
    lines.append("")
    lines.append("Sensitivity analysis (forecast uplift in bps):")
    for _, row in sensitivity.iterrows():
        lines.append(
            f"  {row['shock']:28s} {row['base_forecast']:.4f} -> {row['shocked_forecast']:.4f} "
            f"({row['uplift_bps']:+.0f} bps) {'PASS' if row['pass'] else 'FAIL'}"
        )
    lines.append("")
    lines.append("Model monitoring (PSI vs training reference):")
    for _, row in monitoring.iterrows():
        lines.append(
            f"  {row['column']:18s} drift {row['mean_drift_bps']:+.0f} bps PSI {row['psi']:.3f} {row['status']}"
        )
    lines.append("")
    lines.append("Findings log:")
    for _, row in findings.iterrows():
        lines.append(f"  [{row['severity']}] {row['area']}: {row['detail']} — {row['action']}")
    return "\n".join(lines)
