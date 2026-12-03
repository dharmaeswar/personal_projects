"""PPNR model validation: pre-provision net revenue forecasting and documentation.

A wholesale-risk analytics team forecasts pre-provision net revenue (PPNR)
— net interest income plus noninterest income minus noninterest expense —
under CCAR-style scenarios, then defends the model in SR 11-7-style
documentation. This module validates that model the way an independent
validation team would: scenario ordering (PPNR must fall as conditions
worsen), component sensitivity to macro drivers, out-of-sample backtesting
against realised PPNR, benchmarking against a naive challenger, and a
documentation pack that records purpose, methodology, data, limitations,
results and findings in one place.

All data is synthetic and seeded. No real bank, borrower or regulatory
data is used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

PPNR_DRIVERS = ["gdp_growth", "unemployment_rate", "ten_year_yield", "credit_spread"]
PPNR_COMPONENTS = ["net_interest_income", "noninterest_income", "noninterest_expense"]
N_QUARTERS = 9

# Illustrative CCAR-style PPNR scenario paths (synthetic, not real Fed scenarios).
PPNR_SCENARIOS = {
    "baseline": {
        "gdp_growth": [2.0, 2.1, 2.0, 2.2, 2.1, 2.0, 2.0, 2.1, 2.0],
        "unemployment_rate": [4.5, 4.6, 4.7, 4.7, 4.8, 4.8, 4.9, 4.9, 5.0],
        "ten_year_yield": [4.2, 4.2, 4.3, 4.3, 4.4, 4.4, 4.4, 4.5, 4.5],
        "credit_spread": [150.0, 152.0, 155.0, 155.0, 158.0, 160.0, 160.0, 162.0, 165.0],
    },
    "adverse": {
        "gdp_growth": [0.5, -1.0, -1.5, -0.5, 0.5, 1.0, 1.5, 1.8, 2.0],
        "unemployment_rate": [5.0, 6.0, 7.5, 8.0, 8.0, 7.5, 7.0, 6.5, 6.0],
        "ten_year_yield": [3.5, 3.0, 2.8, 3.0, 3.2, 3.5, 3.8, 4.0, 4.2],
        "credit_spread": [200.0, 300.0, 350.0, 320.0, 280.0, 240.0, 210.0, 190.0, 180.0],
    },
    "severely_adverse": {
        "gdp_growth": [-2.5, -4.0, -3.0, -1.0, 0.5, 1.0, 1.5, 2.0, 2.0],
        "unemployment_rate": [5.5, 7.0, 9.0, 10.0, 10.5, 10.0, 9.5, 9.0, 8.5],
        "ten_year_yield": [3.0, 2.5, 2.2, 2.5, 2.8, 3.0, 3.3, 3.6, 4.0],
        "credit_spread": [250.0, 420.0, 500.0, 480.0, 420.0, 350.0, 300.0, 250.0, 220.0],
    },
}

# True data-generating coefficients (dollars in $ millions per quarter).
# Net interest income rises with GDP and the 10-year yield, falls with
# unemployment. Noninterest income falls in stress. Expenses are sticky:
# they drift up slowly with GDP and barely move with the cycle.
_TRUE_COEFS = {
    "net_interest_income": {"intercept": 620.0, "gdp_growth": 45.0,
                            "unemployment_rate": -28.0, "ten_year_yield": 55.0,
                            "credit_spread": -0.05},
    "noninterest_income": {"intercept": 480.0, "gdp_growth": 18.0,
                           "unemployment_rate": -22.0, "ten_year_yield": 0.0,
                           "credit_spread": -0.12},
    "noninterest_expense": {"intercept": 690.0, "gdp_growth": 6.0,
                            "unemployment_rate": 2.0, "ten_year_yield": 0.0,
                            "credit_spread": 0.0},
}
_NOISE_STD = {"net_interest_income": 18.0, "noninterest_income": 15.0,
              "noninterest_expense": 8.0}


def generate_ppnr_history(n_quarters: int = 40, seed: int = 42) -> pd.DataFrame:
    """Seeded synthetic quarterly PPNR history with macro drivers.

    Macro drivers wander around realistic levels; each PPNR component is a
    linear function of the drivers plus seeded noise, so the fitted model
    recovers the true signs while the backtest still has real error.
    """
    rng = np.random.default_rng(seed)
    quarters = np.arange(1, n_quarters + 1)
    gdp = np.clip(rng.normal(2.0, 1.2, n_quarters), -4.0, 5.0)
    unemployment = np.clip(rng.normal(5.5, 1.5, n_quarters), 3.0, 11.0)
    ten_year = np.clip(rng.normal(4.0, 0.8, n_quarters), 1.5, 6.5)
    spread = np.clip(rng.normal(180.0, 70.0, n_quarters), 80.0, 550.0)
    data = {
        "quarter": quarters,
        "gdp_growth": gdp,
        "unemployment_rate": unemployment,
        "ten_year_yield": ten_year,
        "credit_spread": spread,
    }
    drivers = pd.DataFrame({k: data[k] for k in PPNR_DRIVERS})
    for comp in PPNR_COMPONENTS:
        coefs = _TRUE_COEFS[comp]
        value = np.full(n_quarters, coefs["intercept"], dtype=float)
        for driver in PPNR_DRIVERS:
            value += coefs[driver] * drivers[driver].to_numpy()
        value += rng.normal(0.0, _NOISE_STD[comp], n_quarters)
        data[comp] = np.round(value, 2)
    frame = pd.DataFrame(data)
    frame["ppnr"] = (frame["net_interest_income"] + frame["noninterest_income"]
                     - frame["noninterest_expense"])
    return frame


def ppnr_train_test_split(frame: pd.DataFrame, train_quarters: int = 32):
    """Chronological split: first quarters train, last quarters test."""
    train = frame.iloc[:train_quarters].reset_index(drop=True)
    test = frame.iloc[train_quarters:].reset_index(drop=True)
    return train, test


class PPNRModel:
    """One linear regression per PPNR component on the macro drivers."""

    def __init__(self) -> None:
        self.scaler = StandardScaler()
        self.models = {comp: LinearRegression() for comp in PPNR_COMPONENTS}
        self.residual_std = {comp: 0.0 for comp in PPNR_COMPONENTS}

    def fit(self, df: pd.DataFrame) -> "PPNRModel":
        x = self.scaler.fit_transform(df[PPNR_DRIVERS].to_numpy(dtype=float))
        for comp in PPNR_COMPONENTS:
            y = df[comp].to_numpy(dtype=float)
            self.models[comp].fit(x, y)
            self.residual_std[comp] = float(np.std(y - self.models[comp].predict(x), ddof=1))
        return self

    def predict_components(self, df: pd.DataFrame) -> pd.DataFrame:
        """Component forecasts ($ millions) for each row of ``df``."""
        x = self.scaler.transform(df[PPNR_DRIVERS].to_numpy(dtype=float))
        out = {comp: self.models[comp].predict(x) for comp in PPNR_COMPONENTS}
        return pd.DataFrame(out)

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Total PPNR forecast ($ millions) for each row of ``df``."""
        comps = self.predict_components(df)
        return (comps["net_interest_income"] + comps["noninterest_income"]
                - comps["noninterest_expense"]).to_numpy()


class PPNRBenchmark:
    """Naive challenger: each component forecast at its historical mean."""

    def __init__(self) -> None:
        self.means = {comp: 0.0 for comp in PPNR_COMPONENTS}

    def fit(self, df: pd.DataFrame) -> "PPNRBenchmark":
        for comp in PPNR_COMPONENTS:
            self.means[comp] = float(df[comp].mean())
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        total = sum(self.means[c] for c in
                    ("net_interest_income", "noninterest_income"))
        total -= self.means["noninterest_expense"]
        return np.full(len(df), total)


def scenario_forecast_ppnr(model: PPNRModel, scenario: str) -> pd.DataFrame:
    """9-quarter PPNR forecast under a named scenario path."""
    if scenario not in PPNR_SCENARIOS:
        raise ValueError(f"Unknown PPNR scenario: {scenario!r}. "
                         f"Choose from {sorted(PPNR_SCENARIOS)}")
    path = pd.DataFrame(PPNR_SCENARIOS[scenario])
    path.insert(0, "quarter", np.arange(1, N_QUARTERS + 1))
    comps = model.predict_components(path)
    out = path.copy()
    for comp in PPNR_COMPONENTS:
        out[comp] = np.round(comps[comp].to_numpy(), 2)
    out["ppnr"] = np.round(model.predict(path), 2)
    out["scenario"] = scenario
    return out


def scenario_totals(model: PPNRModel) -> dict:
    """Total 9-quarter PPNR ($ millions) per scenario."""
    return {name: float(scenario_forecast_ppnr(model, name)["ppnr"].sum())
            for name in PPNR_SCENARIOS}


def scenario_ordering_ok(totals: dict) -> bool:
    """PPNR must fall as conditions worsen: baseline > adverse > severely adverse."""
    return bool(totals["baseline"] > totals["adverse"] > totals["severely_adverse"])


def component_sensitivity(model: PPNRModel, reference_df: pd.DataFrame,
                          levels: tuple[float, ...] = (3.0, 5.0, 7.0, 9.0, 11.0)) -> pd.DataFrame:
    """Mean component forecasts as unemployment moves, other drivers at median."""
    medians = reference_df[PPNR_DRIVERS].median()
    rows = []
    for level in levels:
        frame = pd.DataFrame([medians.to_dict()])
        frame["unemployment_rate"] = float(level)
        comps = model.predict_components(frame)
        rows.append({"unemployment_rate": float(level),
                     **{c: float(comps[c].iloc[0]) for c in PPNR_COMPONENTS},
                     "ppnr": float(model.predict(frame)[0])})
    return pd.DataFrame(rows)


def sensitivity_checks(table: pd.DataFrame) -> dict:
    """Expected signs: NII and noninterest income fall with unemployment,
    expenses stay nearly flat (total move under $25mm across the range),
    total PPNR falls."""
    nii = table["net_interest_income"].to_numpy()
    nonint = table["noninterest_income"].to_numpy()
    expense = table["noninterest_expense"].to_numpy()
    ppnr = table["ppnr"].to_numpy()
    return {
        "nii_falls_with_unemployment": bool(np.all(np.diff(nii) <= 1e-9)),
        "noninterest_income_falls_with_unemployment": bool(np.all(np.diff(nonint) <= 1e-9)),
        "expense_nearly_flat": bool(expense.max() - expense.min() < 25.0),
        "ppnr_falls_with_unemployment": bool(np.all(np.diff(ppnr) <= 1e-9)),
    }


def backtest_ppnr(model: PPNRModel, test: pd.DataFrame) -> dict:
    """Out-of-sample accuracy per component and for total PPNR.

    Coverage is the share of realised quarterly PPNR inside a 95%
    prediction interval built from the training residual standard
    deviations (components treated as independent).
    """
    forecast = model.predict_components(test)
    actual_ppnr = test["ppnr"].to_numpy(dtype=float)
    pred_ppnr = model.predict(test)
    sigma_total = float(np.sqrt(sum(model.residual_std[c] ** 2 for c in PPNR_COMPONENTS)))
    half_width = 1.96 * sigma_total
    inside = np.abs(actual_ppnr - pred_ppnr) <= half_width
    out = {
        "n_test_quarters": int(len(test)),
        "ppnr_mae": float(np.mean(np.abs(actual_ppnr - pred_ppnr))),
        "ppnr_bias": float(np.mean(pred_ppnr - actual_ppnr)),
        "coverage_95pct": float(np.mean(inside)),
        "interval_half_width": round(half_width, 2),
    }
    for comp in PPNR_COMPONENTS:
        actual = test[comp].to_numpy(dtype=float)
        pred = forecast[comp].to_numpy()
        out[f"{comp}_mae"] = float(np.mean(np.abs(actual - pred)))
    return out


def benchmark_ppnr(model: PPNRModel, benchmark: PPNRBenchmark,
                   test: pd.DataFrame) -> dict:
    """Champion vs naive-mean challenger on out-of-sample PPNR MAE."""
    actual = test["ppnr"].to_numpy(dtype=float)
    model_mae = float(np.mean(np.abs(actual - model.predict(test))))
    bench_mae = float(np.mean(np.abs(actual - benchmark.predict(test))))
    return {"model_mae": model_mae, "benchmark_mae": bench_mae,
            "model_beats_benchmark": bool(model_mae < bench_mae)}


def documentation_pack(model: PPNRModel, totals: dict, backtest: dict,
                       benchmark: dict, sensitivity: dict) -> dict:
    """SR 11-7-style documentation pack for the PPNR model.

    Records purpose, methodology, data and limitations, validation results
    and findings in one dict so a reviewer can reproduce the validation
    from the report alone.
    """
    findings = []
    if not scenario_ordering_ok(totals):
        findings.append("F-01 (High): scenario PPNR does not fall monotonically "
                        "from baseline to severely adverse — ordering must be fixed "
                        "before the model is used for capital planning.")
    if not all(sensitivity.values()):
        failed = [k for k, v in sensitivity.items() if not v]
        findings.append("F-02 (Medium): sensitivity check failed: "
                        + ", ".join(failed)
                        + " — review the fitted coefficients against economic priors.")
    if backtest["coverage_95pct"] < 0.80:
        findings.append("F-03 (Medium): 95% prediction-interval coverage is "
                        f"{backtest['coverage_95pct']:.2f}, below 0.80 — the interval "
                        "is too narrow for the realised PPNR volatility.")
    if not benchmark["model_beats_benchmark"]:
        findings.append("F-04 (High): the model does not beat the naive-mean "
                        "challenger out of sample — it adds no forecasting value.")
    if not findings:
        findings.append("No material findings: scenario ordering, sensitivity, "
                        "coverage and benchmarking all pass. Monitor quarterly and "
                        "re-validate if the expense base shifts.")
    return {
        "purpose": ("Forecast pre-provision net revenue (net interest income + "
                    "noninterest income - noninterest expense) over a 9-quarter "
                    "CCAR horizon for wholesale-risk capital planning."),
        "methodology": ("One ordinary least-squares regression per PPNR component "
                        "on four macro drivers (GDP growth, unemployment, 10-year "
                        "yield, credit spread), fitted on 32 seeded synthetic "
                        "quarters and tested on the next 8 quarters."),
        "data_and_limitations": ("Synthetic seeded history only; no real bank "
                                 "data. Expenses are modelled as nearly acyclical, "
                                 "which understates restructuring costs in stress. "
                                 "Component residuals are treated as independent "
                                 "when building the PPNR interval."),
        "validation_results": {
            "scenario_totals_9q_$mm": {k: round(v, 2) for k, v in totals.items()},
            "scenario_ordering_pass": scenario_ordering_ok(totals),
            "sensitivity_pass": sensitivity,
            "backtest": {k: (round(v, 2) if isinstance(v, float) else v)
                         for k, v in backtest.items()},
            "benchmark": {k: (round(v, 2) if isinstance(v, float) else v)
                          for k, v in benchmark.items()},
        },
        "findings": findings,
    }


def build_ppnr_section(model: PPNRModel) -> str:
    """Full PPNR validation section for the report (fits, checks, documents)."""
    history = generate_ppnr_history()
    train, test = ppnr_train_test_split(history)
    model.fit(train)
    benchmark = PPNRBenchmark().fit(train)
    totals = scenario_totals(model)
    sens_table = component_sensitivity(model, train)
    sens = sensitivity_checks(sens_table)
    backtest = backtest_ppnr(model, test)
    bench = benchmark_ppnr(model, benchmark, test)
    pack = documentation_pack(model, totals, backtest, bench, sens)

    lines = ["PPNR MODEL VALIDATION (new, Dec 2026 — Wells Fargo WRAM role)",
             "-" * 70,
             f"History: {len(history)} synthetic quarters "
             f"({len(train)} train / {len(test)} test, chronological split).",
             "Components: net interest income + noninterest income "
             "- noninterest expense = PPNR ($ millions).",
             "",
             "Scenario totals (9-quarter PPNR, $ millions):"]
    for name in ("baseline", "adverse", "severely_adverse"):
        lines.append(f"  {name:<18} {totals[name]:>10.2f}")
    lines.append(f"  Scenario ordering (baseline > adverse > severely adverse): "
                 f"{'PASS' if scenario_ordering_ok(totals) else 'FAIL'}")
    lines.append("")
    lines.append("Unemployment sensitivity (mean component forecast, $ millions):")
    for _, row in sens_table.iterrows():
        lines.append(f"  unemployment {row['unemployment_rate']:>4.1f}%: "
                     f"NII {row['net_interest_income']:>7.2f}  "
                     f"noninterest income {row['noninterest_income']:>7.2f}  "
                     f"expense {row['noninterest_expense']:>7.2f}  "
                     f"PPNR {row['ppnr']:>7.2f}")
    for key, value in sens.items():
        lines.append(f"  {key}: {'PASS' if value else 'FAIL'}")
    lines.append("")
    lines.append("Out-of-sample backtest (8 quarters):")
    lines.append(f"  PPNR MAE ${backtest['ppnr_mae']:.2f}mm, bias "
                 f"${backtest['ppnr_bias']:.2f}mm; 95% interval coverage "
                 f"{backtest['coverage_95pct']:.2f} (half-width "
                 f"${backtest['interval_half_width']:.2f}mm).")
    lines.append(f"  Component MAE: NII ${backtest['net_interest_income_mae']:.2f}mm, "
                 f"noninterest income ${backtest['noninterest_income_mae']:.2f}mm, "
                 f"expense ${backtest['noninterest_expense_mae']:.2f}mm.")
    lines.append(f"  Benchmark: model MAE ${bench['model_mae']:.2f}mm vs naive-mean "
                 f"${bench['benchmark_mae']:.2f}mm — "
                 f"{'model wins' if bench['model_beats_benchmark'] else 'MODEL LOSES'}.")
    lines.append("")
    lines.append("Model documentation pack (SR 11-7 style):")
    lines.append(f"  Purpose: {pack['purpose']}")
    lines.append(f"  Methodology: {pack['methodology']}")
    lines.append(f"  Data and limitations: {pack['data_and_limitations']}")
    lines.append("  Findings:")
    for finding in pack["findings"]:
        lines.append(f"    - {finding}")
    return "\n".join(lines)
