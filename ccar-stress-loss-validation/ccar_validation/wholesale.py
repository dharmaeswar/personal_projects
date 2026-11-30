"""Wholesale and small-business credit-loss forecasting model validation
(CCAR / CECL) — risk rating scorecard models across commercial portfolios.

Validates a loss forecaster for wholesale portfolios — commercial &
industrial (C&I), commercial real estate (CRE) and small business — the
way the Wholesale and Small Business Model Validation team would:
independent validation of the credit-loss forecasting models and the
risk rating scorecard models, covering conceptual soundness, assumption
reasonableness, data reliability, performance metrics, monitoring
effectiveness and implementation testing, plus benchmarking, sensitivity
and outcome analysis.

Scorecard checks: rank ordering by rating grade (Gini / accuracy ratio),
calibration of predicted PD against observed defaults per rating grade,
and rating-migration stability (PSI) between the training reference and
a later-vintage current sample.

Calibration uses an exact binomial test per grade, not a fixed ratio
band: with expected defaults below ~1 in the strongest grades, observing
zero defaults is the most likely outcome, so a [0.5x, 2x] observed /
predicted band fails those grades by construction. The binomial test
asks whether the observed default count is consistent with
Binomial(n, predicted PD) at the 5% level, which stays valid at any
grade size — standard low-default-portfolio practice.

All data is synthetic and seeded. No real borrower, bank, or regulatory
data is used.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

SEGMENTS = ("c_and_i", "cre", "small_business")
SEGMENT_LABELS = {
    "c_and_i": "C&I",
    "cre": "CRE",
    "small_business": "Small Business",
}

# 1 = strongest credit, 10 = weakest. PD rises steeply with the grade.
GRADE_PD = {
    1: 0.0005, 2: 0.001, 3: 0.002, 4: 0.004, 5: 0.008,
    6: 0.016, 7: 0.032, 8: 0.064, 9: 0.128, 10: 0.250,
}
SEGMENT_LGD = {"c_and_i": 0.45, "cre": 0.35, "small_business": 0.60}
SEGMENT_LGD_SD = {"c_and_i": 0.10, "cre": 0.10, "small_business": 0.12}
SEGMENT_EFFECT = {"c_and_i": 0.0, "cre": -0.3, "small_business": 0.5}
SEGMENT_UNEMP_COEF = {"c_and_i": 0.35, "cre": 0.25, "small_business": 0.45}
# Remaining life in years, used for the CECL lifetime-loss check.
SEGMENT_LIFE_YEARS = {"c_and_i": 4, "cre": 7, "small_business": 5}

BASE_FEATURES = [
    "gdp_growth",
    "unemployment_rate",
    "cre_price_growth",
    "credit_spread",
    "leverage",
    "dscr",
    "rating_grade",
]


def _grade_pd(grades: np.ndarray) -> np.ndarray:
    return np.array([GRADE_PD[int(g)] for g in grades], dtype=float)


def annual_default_probability(df: pd.DataFrame) -> np.ndarray:
    """Annual default probability from the known data-generating process."""
    seg_effect = df["segment"].map(SEGMENT_EFFECT).to_numpy(dtype=float)
    unemp_coef = df["segment"].map(SEGMENT_UNEMP_COEF).to_numpy(dtype=float)
    grade_logit = np.log(_grade_pd(df["rating_grade"].to_numpy()) /
                         (1.0 - _grade_pd(df["rating_grade"].to_numpy())))
    logit = (
        grade_logit
        + seg_effect
        + unemp_coef * (df["unemployment_rate"].to_numpy(dtype=float) - 5.0)
        - 0.15 * df["gdp_growth"].to_numpy(dtype=float)
        - 0.04 * df["cre_price_growth"].to_numpy(dtype=float)
        + 0.002 * df["credit_spread"].to_numpy(dtype=float)
        + 0.25 * (df["leverage"].to_numpy(dtype=float) - 3.0)
        - 0.30 * (df["dscr"].to_numpy(dtype=float) - 1.5)
    )
    return 1.0 / (1.0 + np.exp(-logit))


def generate_wholesale_portfolio(n_loans: int = 8_000, seed: int = 21) -> pd.DataFrame:
    """Generate a seeded synthetic wholesale portfolio with observed losses."""
    rng = np.random.default_rng(seed)

    segments = rng.choice(
        ["c_and_i", "cre", "small_business"],
        size=n_loans,
        p=[0.40, 0.30, 0.30],
    )
    # Rating grades skew toward the middle; small business skews weaker.
    grade_probs = np.array([0.02, 0.05, 0.10, 0.16, 0.22, 0.18, 0.13, 0.08, 0.04, 0.02])
    grade_probs_sb = np.array([0.01, 0.03, 0.07, 0.12, 0.20, 0.20, 0.15, 0.11, 0.07, 0.04])
    rating_grade = np.array([
        rng.choice(np.arange(1, 11),
                   p=grade_probs_sb if seg == "small_business" else grade_probs)
        for seg in segments
    ])
    origination_year = rng.integers(2019, 2026, n_loans)

    gdp_growth = rng.normal(2.0, 1.5, n_loans)
    unemployment_rate = rng.normal(5.0, 1.8, n_loans).clip(2.0, 12.0)
    cre_price_growth = rng.normal(2.5, 5.0, n_loans)
    credit_spread = rng.normal(150.0, 60.0, n_loans).clip(40.0, 500.0)

    leverage = rng.normal(3.0, 1.2, n_loans).clip(0.5, 8.0)
    dscr = rng.normal(1.5, 0.5, n_loans).clip(0.5, 4.0)
    loan_balance = rng.lognormal(np.log(2_500_000.0), 1.1, n_loans)

    df = pd.DataFrame(
        {
            "loan_id": np.arange(1, n_loans + 1),
            "segment": segments,
            "origination_year": origination_year,
            "rating_grade": rating_grade.astype(int),
            "leverage": np.round(leverage, 2),
            "dscr": np.round(dscr, 2),
            "loan_balance": np.round(loan_balance, 2),
            "gdp_growth": np.round(gdp_growth, 3),
            "unemployment_rate": np.round(unemployment_rate, 3),
            "cre_price_growth": np.round(cre_price_growth, 3),
            "credit_spread": np.round(credit_spread, 1),
        }
    )
    prob_default = annual_default_probability(df)
    lgd_mean = df["segment"].map(SEGMENT_LGD).to_numpy(dtype=float)
    lgd_sd = df["segment"].map(SEGMENT_LGD_SD).to_numpy(dtype=float)
    lgd = rng.normal(lgd_mean, lgd_sd).clip(0.10, 0.90)
    defaulted = rng.random(n_loans) < prob_default
    observed_loss_rate = np.clip(
        defaulted * lgd + rng.normal(0.0, 0.005, n_loans), 0.0, 1.0
    )
    df["observed_loss_rate"] = np.round(observed_loss_rate, 4)
    df["defaulted"] = defaulted.astype(int)
    df["predicted_pd_dgp"] = np.round(prob_default, 5)
    return df


def _feature_matrix(df: pd.DataFrame) -> np.ndarray:
    """Base features plus segment dummies and unemployment x segment terms."""
    base = df[BASE_FEATURES].to_numpy(dtype=float)
    is_cre = (df["segment"] == "cre").to_numpy(dtype=float).reshape(-1, 1)
    is_sb = (df["segment"] == "small_business").to_numpy(dtype=float).reshape(-1, 1)
    unemp = df["unemployment_rate"].to_numpy(dtype=float).reshape(-1, 1)
    return np.hstack([base, is_cre, is_sb, unemp * is_cre, unemp * is_sb])


class WholesaleChampionModel:
    """Logistic-regression default forecaster with per-segment severity."""

    def __init__(self) -> None:
        self.scaler = StandardScaler()
        self.model = LogisticRegression(max_iter=1000, C=1.0)
        self.severity: dict[str, float] = {seg: 1.0 for seg in SEGMENTS}

    def fit(self, df: pd.DataFrame) -> "WholesaleChampionModel":
        x = self.scaler.fit_transform(_feature_matrix(df))
        self.model.fit(x, df["defaulted"].to_numpy())
        for seg in SEGMENTS:
            defaulted = df[(df["segment"] == seg) & (df["defaulted"] == 1)]
            if len(defaulted):
                self.severity[seg] = float(defaulted["observed_loss_rate"].mean())
        return self

    def predict_pd(self, df: pd.DataFrame) -> np.ndarray:
        x = self.scaler.transform(_feature_matrix(df))
        return self.model.predict_proba(x)[:, 1]

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        prob = self.predict_pd(df)
        sev = df["segment"].map(self.severity).to_numpy(dtype=float)
        return np.clip(prob * sev, 0.0, 1.0)


def gini_coefficient(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Gini coefficient (2 * AUC - 1) for a default rank-ordering."""
    order = np.argsort(y_score)
    ranked = y_true[order]
    n = len(y_true)
    n_pos = int(ranked.sum())
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    positions = np.arange(1, n + 1)
    rank_sum = float(positions[ranked == 1].sum())
    auc = (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(2.0 * auc - 1.0)


def scorecard_rank_ordering(model, df: pd.DataFrame) -> pd.DataFrame:
    """Gini / accuracy ratio per segment for the risk rating scorecard."""
    pd_pred = model.predict_pd(df)
    rows = []
    for seg in SEGMENTS:
        mask = (df["segment"] == seg).to_numpy()
        gini = gini_coefficient(
            df.loc[mask, "defaulted"].to_numpy(dtype=float), pd_pred[mask]
        )
        rows.append({
            "segment": seg,
            "n": int(mask.sum()),
            "defaults": int(df.loc[mask, "defaulted"].sum()),
            "gini": gini,
        })
    return pd.DataFrame(rows)


def scorecard_calibration_by_grade(model, df: pd.DataFrame) -> pd.DataFrame:
    """Predicted PD vs observed default rate per rating grade (all segments)."""
    pd_pred = model.predict_pd(df)
    rows = []
    for grade in range(1, 11):
        mask = (df["rating_grade"] == grade).to_numpy()
        if int(mask.sum()) < 30:
            continue
        rows.append({
            "rating_grade": grade,
            "n": int(mask.sum()),
            "predicted_pd": float(np.mean(pd_pred[mask])),
            "observed_default_rate": float(np.mean(df.loc[mask, "defaulted"])),
            "expected_pd": GRADE_PD[grade],
        })
    return pd.DataFrame(rows)


def grade_calibration_pvalue(n: int, observed_defaults: int, predicted_pd: float) -> float:
    """Two-sided exact binomial p-value for one rating grade's calibration.

    Pass means the observed default count is consistent with
    Binomial(n, predicted_pd) at the 5% level. A fixed ratio band on the
    observed rate is not valid for low-default grades: grade 2 has
    n=75 and expected defaults 0.07, so zero observed defaults is the
    overwhelmingly likely outcome (p ~ 0.93), yet its observed/predicted
    ratio is 0 and any ratio band fails it. The exact test keeps those
    grades honest instead of forcing a pass or a spurious fail.
    """
    return float(binomtest(observed_defaults, n, predicted_pd, alternative="two-sided").pvalue)


def _psi(expected: np.ndarray, actual: np.ndarray, buckets: int = 10) -> float:
    """Population stability index between two distributions of one variable."""
    quantiles = np.quantile(expected, np.linspace(0, 1, buckets + 1))
    quantiles[0] -= 1e-6
    quantiles[-1] += 1e-6
    e_perc, _ = np.histogram(expected, bins=quantiles)
    a_perc, _ = np.histogram(actual, bins=quantiles)
    e_perc = np.maximum(e_perc / len(expected), 1e-4)
    a_perc = np.maximum(a_perc / len(actual), 1e-4)
    return float(np.sum((a_perc - e_perc) * np.log(a_perc / e_perc)))


def rating_migration_stability(reference: pd.DataFrame, current: pd.DataFrame) -> dict:
    """PSI of the rating-grade mix and of predicted PD between vintages."""
    return {
        "rating_grade_psi": _psi(
            reference["rating_grade"].to_numpy(dtype=float),
            current["rating_grade"].to_numpy(dtype=float),
        ),
        "grade_1_4_share_ref": float((reference["rating_grade"] <= 4).mean()),
        "grade_1_4_share_cur": float((current["rating_grade"] <= 4).mean()),
        "grade_9_10_share_ref": float((reference["rating_grade"] >= 9).mean()),
        "grade_9_10_share_cur": float((current["rating_grade"] >= 9).mean()),
    }


def segment_outcome_analysis(model, test: pd.DataFrame) -> pd.DataFrame:
    """Per-segment bias / MAE / RMSE / hit rate vs a per-segment benchmark."""
    forecast = model.predict(test)
    rows = []
    for seg in SEGMENTS:
        mask = (test["segment"] == seg).to_numpy()
        actual = test.loc[mask, "observed_loss_rate"].to_numpy()
        pred = forecast[mask]
        bench = float(actual.mean())
        err = pred - actual
        rows.append({
            "segment": seg,
            "n": int(mask.sum()),
            "bias": float(np.mean(err)),
            "mae": float(np.mean(np.abs(err))),
            "rmse": float(np.sqrt(np.mean(err ** 2))),
            "hit_rate": float(np.mean(np.abs(err) <= 0.02)),
            "benchmark_mae": float(np.mean(np.abs(bench - actual))),
        })
    return pd.DataFrame(rows)


def cecl_lifetime_loss(model, df: pd.DataFrame, seed: int = 31) -> pd.DataFrame:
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
            ).clip(0.10, 0.90)
            realised += defaulted * lgd
        realised_lifetime = float(np.mean(realised))
        rows.append({
            "segment": seg,
            "n": int(mask.sum()),
            "forecast_lifetime_loss": forecast_lifetime,
            "realised_lifetime_loss": realised_lifetime,
            "coverage": forecast_lifetime / realised_lifetime if realised_lifetime else float("nan"),
        })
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
            rows.append({
                "unemployment_rate": float(level),
                "segment": seg,
                "mean_forecast_loss_rate": float(sub["forecast"].mean()),
            })
    return pd.DataFrame(rows)


def validate_wholesale_model(model, train: pd.DataFrame, test: pd.DataFrame,
                             full_df: pd.DataFrame, current: pd.DataFrame) -> list[dict]:
    """Run every wholesale validation check for one fitted model."""
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "status": "pass" if passed else "fail",
                       "detail": detail})

    # 1. Scorecard rank ordering (Gini per segment).
    gini = scorecard_rank_ordering(model, test)
    add("scorecard_rank_ordering_gini",
        bool((gini["gini"] > 0.50).all()),
        "; ".join(
            f"{SEGMENT_LABELS[r['segment']]}: Gini {r['gini']:.3f} "
            f"(n={r['n']}, defaults={r['defaults']})"
            for _, r in gini.iterrows()))

    # 2. Scorecard calibration by rating grade: exact binomial test per
    # grade (see grade_calibration_pvalue). The previous fixed [0.5x, 2x]
    # ratio band failed grades 2–4 by construction — expected defaults
    # 0.07 / 0.39 / 1.62, so zero observed defaults is the likely outcome
    # there, not miscalibration. Grades 5–10 were already inside the band.
    calib = scorecard_calibration_by_grade(model, test)
    pvalues: list[float] = []
    details: list[str] = []
    for _, r in calib.iterrows():
        n = int(r["n"])
        k = int(round(float(r["observed_default_rate"]) * n))
        p = grade_calibration_pvalue(n, k, float(r["predicted_pd"]))
        pvalues.append(p)
        details.append(
            f"grade {int(r['rating_grade'])}: predicted PD {r['predicted_pd']:.4f} "
            f"vs observed {r['observed_default_rate']:.4f} (n={n}, defaults={k}, "
            f"binomial p={p:.3f})"
        )
    add("scorecard_calibration_by_grade",
        all(p >= 0.05 for p in pvalues),
        "; ".join(details))

    # 3. Rating-grade monotonicity: worse grade must mean higher predicted PD.
    grade_means = calib.set_index("rating_grade")["predicted_pd"]
    monotone = bool(np.all(np.diff(grade_means.to_numpy()) > 0))
    add("rating_grade_monotonicity",
        monotone,
        "mean predicted PD by grade: " + ", ".join(
            f"{int(g)}={grade_means[g]:.4f}" for g in grade_means.index))

    # 4. Rating-migration stability between training reference and current vintage.
    stab = rating_migration_stability(train, current)
    add("rating_migration_stability",
        stab["rating_grade_psi"] < 0.10,
        f"rating-grade PSI {stab['rating_grade_psi']:.4f}; "
        f"grades 1-4 share {stab['grade_1_4_share_ref']:.3f} -> "
        f"{stab['grade_1_4_share_cur']:.3f}; grades 9-10 share "
        f"{stab['grade_9_10_share_ref']:.3f} -> {stab['grade_9_10_share_cur']:.3f}")

    # 5. Data reliability: missing, duplicates, out-of-range grades/leverage/DSCR.
    issues = 0
    issues += int(full_df.isna().sum().sum())
    issues += int(full_df.duplicated(subset=["loan_id"]).sum())
    issues += int(((full_df["rating_grade"] < 1) | (full_df["rating_grade"] > 10)).sum())
    issues += int(((full_df["leverage"] < 0.5) | (full_df["leverage"] > 8.0)).sum())
    issues += int(((full_df["dscr"] < 0.5) | (full_df["dscr"] > 4.0)).sum())
    add("data_reliability",
        issues == 0,
        f"{issues} issues across missing values, duplicate loan ids, "
        "out-of-range rating grades, leverage and DSCR")

    # 6. Outcome analysis per segment vs benchmark.
    outcomes = segment_outcome_analysis(model, test)
    beaten = outcomes[outcomes["mae"] < outcomes["benchmark_mae"]]
    add("segment_outcome_analysis",
        len(beaten) == len(outcomes),
        "; ".join(
            f"{SEGMENT_LABELS[r['segment']]}: MAE {r['mae']:.4f} vs benchmark "
            f"{r['benchmark_mae']:.4f} (bias {r['bias']:+.4f}, hit {r['hit_rate']:.2f})"
            for _, r in outcomes.iterrows()))

    # 7. CECL lifetime-loss coverage.
    cecl = cecl_lifetime_loss(model, full_df)
    in_band = cecl[(cecl["coverage"] >= 0.80) & (cecl["coverage"] <= 1.25)]
    add("cecl_lifetime_coverage",
        len(in_band) == len(cecl),
        "; ".join(
            f"{SEGMENT_LABELS[r['segment']]}: forecast {r['forecast_lifetime_loss']:.4f} "
            f"vs realised {r['realised_lifetime_loss']:.4f} "
            f"(coverage {r['coverage']:.3f})"
            for _, r in cecl.iterrows()))

    # 8. Sensitivity: unemployment +2pp must raise forecast losses, small
    # business steepest (highest unemployment coefficient in the DGP).
    sens = segment_sensitivity(model, test)
    slopes = {}
    monotone_sens = True
    for seg in SEGMENTS:
        sub = sens[sens["segment"] == seg].sort_values("unemployment_rate")
        vals = sub["mean_forecast_loss_rate"].to_numpy()
        monotone_sens = monotone_sens and bool(np.all(np.diff(vals) > 0))
        slopes[seg] = float((vals[-1] - vals[0]) / 8.0)
    ordered = slopes["small_business"] > slopes["c_and_i"] > slopes["cre"]
    add("segment_unemployment_sensitivity",
        monotone_sens and ordered,
        "loss-rate slope per 1pp unemployment: small business "
        f"{slopes['small_business']:.4f}, C&I {slopes['c_and_i']:.4f}, "
        f"CRE {slopes['cre']:.4f}; monotone in every segment: {monotone_sens}")

    return checks


def build_wholesale_section(model, train: pd.DataFrame, test: pd.DataFrame,
                            full_df: pd.DataFrame, current: pd.DataFrame) -> str:
    """Render the wholesale credit-loss validation checks as a report section."""
    lines = ["WHOLESALE & SMALL-BUSINESS CREDIT-LOSS FORECASTING MODEL VALIDATION (CCAR / CECL)",
             "-" * 70,
             "Validates the wholesale loss forecaster on C&I, CRE and small-business",
             "segments: risk rating scorecard rank ordering (Gini) and calibration by",
             "rating grade, rating-migration stability, outcomes analysis per segment,",
             "CECL lifetime-loss coverage, and unemployment sensitivity per segment.",
             ""]
    for check in validate_wholesale_model(model, train, test, full_df, current):
        lines.append(f"[{check['status'].upper()}] {check['check']}: {check['detail']}")
    return "\n".join(lines)
