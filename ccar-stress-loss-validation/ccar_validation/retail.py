"""Retail credit-loss forecasting model validation (CCAR / CECL).

Validates a loss forecaster for retail portfolios — credit card, auto and
mortgage — the way the Retail Credit Loss Forecasting Model Validation
team would: outcomes analysis per segment, vintage loss curves, CECL
lifetime-loss coverage, and unemployment sensitivity per segment.

All data is synthetic and seeded. No real borrower, bank, or regulatory
data is used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

SEGMENTS = ("credit_card", "auto", "mortgage")

SEGMENT_LGD = {"credit_card": 0.85, "auto": 0.55, "mortgage": 0.30}
SEGMENT_LGD_SD = {"credit_card": 0.05, "auto": 0.08, "mortgage": 0.08}
SEGMENT_EFFECT = {"credit_card": 1.3, "auto": 0.0, "mortgage": -1.0}
SEGMENT_UNEMP_COEF = {"credit_card": 0.45, "auto": 0.30, "mortgage": 0.18}
# Remaining life in years, used for the CECL lifetime-loss check.
SEGMENT_LIFE_YEARS = {"credit_card": 3, "auto": 4, "mortgage": 10}
# Months-on-book where the seasoning peak sits, per segment.
SEGMENT_SEASONING_PEAK = {"credit_card": 18, "auto": 24, "mortgage": 36}
SEGMENT_SEASONING_HEIGHT = {"credit_card": 0.5, "auto": 0.4, "mortgage": 0.3}

MOB_BUCKETS = [(1, 6), (7, 12), (13, 24), (25, 36), (37, 60)]

BASE_FEATURES = [
    "gdp_growth",
    "unemployment_rate",
    "hpi_growth",
    "credit_spread",
    "ltv",
    "fico_score",
    "months_on_book",
]


def _seasoning(months_on_book: np.ndarray, segment: np.ndarray) -> np.ndarray:
    """Seasoning bump: losses peak a few months after origination, then fade."""
    out = np.zeros(len(months_on_book))
    for seg in SEGMENTS:
        mask = segment == seg
        peak = SEGMENT_SEASONING_PEAK[seg]
        height = SEGMENT_SEASONING_HEIGHT[seg]
        width = 12.0 if seg == "credit_card" else 14.0 if seg == "auto" else 18.0
        out[mask] = height * np.exp(-0.5 * ((months_on_book[mask] - peak) / width) ** 2)
    return out


def annual_default_probability(df: pd.DataFrame) -> np.ndarray:
    """Annual default probability from the known data-generating process."""
    seg_effect = df["segment"].map(SEGMENT_EFFECT).to_numpy(dtype=float)
    unemp_coef = df["segment"].map(SEGMENT_UNEMP_COEF).to_numpy(dtype=float)
    logit = (
        -3.2
        + seg_effect
        + unemp_coef * df["unemployment_rate"].to_numpy(dtype=float)
        - 0.20 * df["gdp_growth"].to_numpy(dtype=float)
        - 0.05 * df["hpi_growth"].to_numpy(dtype=float)
        + 0.003 * df["credit_spread"].to_numpy(dtype=float)
        + 0.02 * (df["ltv"].to_numpy(dtype=float) - 70.0)
        - 0.006 * (df["fico_score"].to_numpy(dtype=float) - 700.0)
        + _seasoning(
            df["months_on_book"].to_numpy(dtype=float),
            df["segment"].to_numpy(),
        )
    )
    return 1.0 / (1.0 + np.exp(-logit))


def generate_retail_portfolio(n_loans: int = 10_000, seed: int = 7) -> pd.DataFrame:
    """Generate a seeded synthetic retail portfolio with observed loss rates."""
    rng = np.random.default_rng(seed)

    segments = rng.choice(
        ["credit_card", "auto", "mortgage"],
        size=n_loans,
        p=[0.35, 0.30, 0.35],
    )
    months_on_book = rng.integers(1, 61, n_loans)
    origination_year = rng.integers(2018, 2026, n_loans)

    gdp_growth = rng.normal(2.0, 1.5, n_loans)
    unemployment_rate = rng.normal(5.0, 1.8, n_loans).clip(2.0, 12.0)
    hpi_growth = rng.normal(3.0, 4.0, n_loans)
    credit_spread = rng.normal(150.0, 60.0, n_loans).clip(40.0, 500.0)

    ltv = rng.normal(70.0, 15.0, n_loans).clip(20.0, 100.0)
    fico_score = rng.normal(700.0, 60.0, n_loans).clip(500.0, 850.0)
    loan_balance = rng.lognormal(np.log(60_000.0), 0.9, n_loans)

    df = pd.DataFrame(
        {
            "loan_id": np.arange(1, n_loans + 1),
            "segment": segments,
            "origination_year": origination_year,
            "months_on_book": months_on_book,
            "ltv": np.round(ltv, 2),
            "fico_score": np.round(fico_score, 0).astype(int),
            "loan_balance": np.round(loan_balance, 2),
            "gdp_growth": np.round(gdp_growth, 3),
            "unemployment_rate": np.round(unemployment_rate, 3),
            "hpi_growth": np.round(hpi_growth, 3),
            "credit_spread": np.round(credit_spread, 1),
        }
    )
    prob_loss = annual_default_probability(df)
    lgd_mean = df["segment"].map(SEGMENT_LGD).to_numpy(dtype=float)
    lgd_sd = df["segment"].map(SEGMENT_LGD_SD).to_numpy(dtype=float)
    lgd = rng.normal(lgd_mean, lgd_sd).clip(0.10, 0.95)
    defaulted = rng.random(n_loans) < prob_loss
    observed_loss_rate = np.clip(
        defaulted * lgd + rng.normal(0.0, 0.005, n_loans), 0.0, 1.0
    )
    df["observed_loss_rate"] = np.round(observed_loss_rate, 4)
    df["defaulted"] = defaulted.astype(int)
    return df


def _feature_matrix(df: pd.DataFrame) -> np.ndarray:
    """Base features plus segment dummies, unemployment x segment terms,
    and a quadratic months-on-book term for the seasoning curve."""
    base = df[BASE_FEATURES].to_numpy(dtype=float)
    mob = df["months_on_book"].to_numpy(dtype=float)
    mob_sq = (((mob - 24.0) / 24.0) ** 2).reshape(-1, 1)
    is_auto = (df["segment"] == "auto").to_numpy(dtype=float).reshape(-1, 1)
    is_card = (df["segment"] == "credit_card").to_numpy(dtype=float).reshape(-1, 1)
    unemp = df["unemployment_rate"].to_numpy(dtype=float).reshape(-1, 1)
    return np.hstack([base, mob_sq, is_auto, is_card, unemp * is_auto, unemp * is_card])


class RetailChampionModel:
    """Logistic-regression default forecaster with per-segment severity.

    The segment dummies and unemployment x segment interactions let the
    model learn that credit-card losses react more strongly to unemployment
    than mortgage losses do.
    """

    def __init__(self) -> None:
        self.scaler = StandardScaler()
        self.model = LogisticRegression(max_iter=1000, C=1.0)
        self.severity: dict[str, float] = {seg: 1.0 for seg in SEGMENTS}

    def fit(self, df: pd.DataFrame) -> "RetailChampionModel":
        x = self.scaler.fit_transform(_feature_matrix(df))
        self.model.fit(x, df["defaulted"].to_numpy())
        for seg in SEGMENTS:
            defaulted = df[(df["segment"] == seg) & (df["defaulted"] == 1)]
            if len(defaulted):
                self.severity[seg] = float(defaulted["observed_loss_rate"].mean())
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        x = self.scaler.transform(_feature_matrix(df))
        prob = self.model.predict_proba(x)[:, 1]
        sev = df["segment"].map(self.severity).to_numpy(dtype=float)
        return np.clip(prob * sev, 0.0, 1.0)


def segment_outcome_analysis(model, test: pd.DataFrame) -> pd.DataFrame:
    """Per-segment bias / MAE / RMSE / hit rate vs a per-segment benchmark.

    Benchmark: the segment's historical mean loss rate (no features).
    """
    forecast = model.predict(test)
    rows = []
    for seg in SEGMENTS:
        mask = (test["segment"] == seg).to_numpy()
        actual = test.loc[mask, "observed_loss_rate"].to_numpy()
        pred = forecast[mask]
        bench = float(actual.mean())
        err = pred - actual
        rows.append(
            {
                "segment": seg,
                "n": int(mask.sum()),
                "bias": float(np.mean(err)),
                "mae": float(np.mean(np.abs(err))),
                "rmse": float(np.sqrt(np.mean(err**2))),
                "hit_rate": float(np.mean(np.abs(err) <= 0.02)),
                "benchmark_mae": float(np.mean(np.abs(bench - actual))),
            }
        )
    return pd.DataFrame(rows)


def vintage_loss_curve(df: pd.DataFrame) -> pd.DataFrame:
    """Mean observed loss rate by months-on-book bucket and segment."""
    rows = []
    for lo, hi in MOB_BUCKETS:
        mask = (df["months_on_book"] >= lo) & (df["months_on_book"] <= hi)
        for seg in SEGMENTS:
            sub = df[mask & (df["segment"] == seg)]
            rows.append(
                {
                    "months_on_book": f"{lo}-{hi}",
                    "segment": seg,
                    "n": int(len(sub)),
                    "mean_loss_rate": float(sub["observed_loss_rate"].mean()) if len(sub) else float("nan"),
                }
            )
    return pd.DataFrame(rows)


def cecl_lifetime_loss(model, df: pd.DataFrame, seed: int = 11) -> pd.DataFrame:
    """CECL lifetime-loss coverage per segment.

    Forecast lifetime loss = predicted annual loss rate x remaining life in
    years. Realised lifetime loss is simulated year by year from the known
    data-generating process (fresh noise, so the forecast is genuinely
    tested). Coverage = forecast / realised; the [0.80, 1.25] band is the
    same tolerance used for the back-test in the ECL validation project.
    """
    rng = np.random.default_rng(seed)
    forecast = model.predict(df)
    annual_pd = annual_default_probability(df)
    rows = []
    for seg in SEGMENTS:
        mask = (df["segment"] == seg).to_numpy()
        years = SEGMENT_LIFE_YEARS[seg]
        forecast_lifetime = float(np.mean(forecast[mask])) * years
        realised = np.zeros(int(mask.sum()))
        for _ in range(years):
            defaulted = rng.random(int(mask.sum())) < annual_pd[mask]
            lgd = rng.normal(
                SEGMENT_LGD[seg], SEGMENT_LGD_SD[seg], int(mask.sum())
            ).clip(0.10, 0.95)
            realised += defaulted * lgd
        realised_lifetime = float(np.mean(realised))
        rows.append(
            {
                "segment": seg,
                "n": int(mask.sum()),
                "forecast_lifetime_loss": forecast_lifetime,
                "realised_lifetime_loss": realised_lifetime,
                "coverage": forecast_lifetime / realised_lifetime if realised_lifetime else float("nan"),
            }
        )
    return pd.DataFrame(rows)


def segment_sensitivity(
    model,
    reference_df: pd.DataFrame,
    levels: tuple[float, ...] = (3.0, 5.0, 7.0, 9.0, 11.0),
) -> pd.DataFrame:
    """Mean forecast loss rate per segment as unemployment moves, others median."""
    medians = reference_df[BASE_FEATURES].median(numeric_only=True)
    rows = []
    for level in levels:
        scenario_df = reference_df.copy()
        for col in BASE_FEATURES:
            scenario_df[col] = float(medians[col])
        scenario_df["unemployment_rate"] = float(level)
        preds = model.predict(scenario_df)
        scenario_df["forecast"] = preds
        for seg in SEGMENTS:
            sub = scenario_df[scenario_df["segment"] == seg]
            rows.append(
                {
                    "unemployment_rate": float(level),
                    "segment": seg,
                    "mean_forecast_loss_rate": float(sub["forecast"].mean()),
                }
            )
    return pd.DataFrame(rows)


def validate_retail_model(model, train: pd.DataFrame, test: pd.DataFrame,
                          full_df: pd.DataFrame) -> list[dict]:
    """Run every retail validation check for one fitted model."""
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "status": "pass" if passed else "fail",
                       "detail": detail})

    outcomes = segment_outcome_analysis(model, test)
    beaten = outcomes[outcomes["mae"] < outcomes["benchmark_mae"]]
    add("segment_outcome_analysis",
        len(beaten) == len(outcomes),
        "; ".join(
            f"{r['segment']}: MAE {r['mae']:.4f} vs benchmark {r['benchmark_mae']:.4f} "
            f"(bias {r['bias']:+.4f}, hit {r['hit_rate']:.2f})"
            for _, r in outcomes.iterrows()))

    curve = vintage_loss_curve(full_df)
    pivot = curve.pivot(index="months_on_book", columns="segment",
                        values="mean_loss_rate")
    card_peak = str(pivot["credit_card"].idxmax())
    mortgage_lowest = bool((pivot["mortgage"] < pivot["credit_card"]).all()
                           and (pivot["mortgage"] < pivot["auto"]).all())
    add("vintage_loss_curves",
        card_peak == "13-24" and mortgage_lowest,
        "card loss peaks in months-on-book " + card_peak + "; "
        "mortgage lowest in every bucket: " + str(mortgage_lowest) + "; "
        "card curve: " + ", ".join(
            f"{idx}={pivot.loc[idx, 'credit_card']:.4f}"
            for idx in pivot.index))

    cecl = cecl_lifetime_loss(model, full_df)
    in_band = cecl[(cecl["coverage"] >= 0.80) & (cecl["coverage"] <= 1.25)]
    add("cecl_lifetime_coverage",
        len(in_band) == len(cecl),
        "; ".join(
            f"{r['segment']}: forecast {r['forecast_lifetime_loss']:.4f} vs "
            f"realised {r['realised_lifetime_loss']:.4f} "
            f"(coverage {r['coverage']:.3f})"
            for _, r in cecl.iterrows()))

    sens = segment_sensitivity(model, test)
    slopes = {}
    monotone = True
    for seg in SEGMENTS:
        sub = sens[sens["segment"] == seg].sort_values("unemployment_rate")
        vals = sub["mean_forecast_loss_rate"].to_numpy()
        monotone = monotone and bool(np.all(np.diff(vals) > 0))
        slopes[seg] = float((vals[-1] - vals[0]) / 8.0)
    ordered = slopes["credit_card"] > slopes["auto"] > slopes["mortgage"]
    add("segment_unemployment_sensitivity",
        monotone and ordered,
        "loss-rate slope per 1pp unemployment: card "
        f"{slopes['credit_card']:.4f}, auto {slopes['auto']:.4f}, "
        f"mortgage {slopes['mortgage']:.4f}; monotone in every segment: {monotone}")
    return checks


def build_retail_section(model, train: pd.DataFrame, test: pd.DataFrame,
                         full_df: pd.DataFrame) -> str:
    """Render the retail credit-loss validation checks as a report section."""
    lines = ["RETAIL CREDIT-LOSS FORECASTING MODEL VALIDATION (CCAR / CECL)",
             "-" * 70,
             "Validates the retail loss forecaster on credit-card, auto and",
             "mortgage segments: outcomes analysis per segment, vintage loss",
             "curves by months-on-book, CECL lifetime-loss coverage, and",
             "unemployment sensitivity per segment.",
             ""]
    for check in validate_retail_model(model, train, test, full_df):
        lines.append(f"[{check['status'].upper()}] {check['check']}: {check['detail']}")
    return "\n".join(lines)
