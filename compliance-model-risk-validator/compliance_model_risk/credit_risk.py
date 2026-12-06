"""Commercial credit risk-rating model validation.

The piece of a Senior Credit Analyst's job that touches model risk: the
bank's risk-rating model assigns every commercial borrower a grade, and
a second-line validator checks whether those grades still rank-order
default risk, whether the grade PDs are calibrated, whether covenant
tests catch weak borrowers, whether the financial spreads the rating
rests on recompute correctly, and whether base/downside projections
bound what actually happened.

All data is synthetic and seeded. No real bank, borrower, or loan data
is used, and nothing here is a claim about any real institution.
"""

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from .outcomes import ks_statistic

# Rating grades: 1 is the strongest borrower, 10 the weakest.
GRADES = list(range(1, 11))

# Expected one-year probability of default per grade, the model's
# published calibration. Grades 1-3 are investment-grade-like, 8-10
# are criticized / watch-list territory.
EXPECTED_PD = {
    1: 0.001,
    2: 0.003,
    3: 0.008,
    4: 0.020,
    5: 0.045,
    6: 0.090,
    7: 0.160,
    8: 0.260,
    9: 0.400,
    10: 0.600,
}

# Covenant thresholds for the commercial book.
DSCR_FLOOR = 1.20
LEVERAGE_CAP = 4.0
CURRENT_RATIO_FLOOR = 1.00


def generate_borrower_book(n=4000, seed=11):
    """Synthetic commercial borrower book.

    Each row is one borrower with audited-style financials, the
    risk-rating grade the model assigned, and whether the borrower
    defaulted within one year. The grade is driven by the same
    financial ratios an underwriter reads: leverage, interest
    coverage, liquidity, and profitability.
    """
    rng = np.random.default_rng(seed)
    ebitda = np.exp(rng.normal(2.0, 0.9, n))  # $m
    debt = ebitda * np.exp(rng.normal(0.7, 0.55, n))
    interest = debt * rng.uniform(0.04, 0.09, n)
    current_assets = np.exp(rng.normal(2.2, 0.8, n))
    current_liabilities = current_assets * np.exp(rng.normal(-0.35, 0.45, n))
    revenue = ebitda / rng.uniform(0.08, 0.30, n)
    leverage = debt / ebitda
    coverage = ebitda / interest
    current_ratio = current_assets / current_liabilities
    margin = ebitda / revenue
    # Latent risk score: worse ratios -> higher risk. The score sets
    # the grade; the grade's published PD then drives defaults, the
    # way a rating model is specified — so the validator tests whether
    # the grade-to-default mapping holds in the realised book.
    z = (
        -3.4
        + 0.55 * np.log(leverage)
        - 0.45 * np.log(np.clip(coverage, 0.2, 20.0))
        - 0.50 * np.log(np.clip(current_ratio, 0.2, 5.0))
        - 2.0 * margin
    )
    score = z + rng.normal(0.0, 0.35, n)
    cutoffs = np.quantile(score, np.linspace(0.0, 1.0, 11)[1:-1])
    grade = np.searchsorted(cutoffs, score) + 1
    pd_by_grade = np.array([EXPECTED_PD[int(g)] for g in grade])
    pd_noisy = np.clip(
        pd_by_grade * np.exp(rng.normal(0.0, 0.3, n)), 0.0, 0.95
    )
    default = (rng.random(n) < pd_noisy).astype(int)
    return pd.DataFrame(
        {
            "ebitda": ebitda,
            "total_debt": debt,
            "interest_expense": interest,
            "current_assets": current_assets,
            "current_liabilities": current_liabilities,
            "revenue": revenue,
            "leverage": leverage,
            "interest_coverage": coverage,
            "current_ratio": current_ratio,
            "operating_margin": margin,
            "risk_rating": grade,
            "defaulted": default,
        }
    )


def rating_rank_order(ratings, defaults):
    """Does the grade still rank-order default risk?

    Higher grade numbers must mean higher default risk, so the score
    fed to ROC-AUC/KS is the grade itself.
    """
    ratings = np.asarray(ratings)
    defaults = np.asarray(defaults)
    return {
        "roc_auc": float(roc_auc_score(defaults, ratings)),
        "ks": ks_statistic(defaults, ratings.astype(float)),
        "default_rate": float(defaults.mean()),
        "n": int(len(defaults)),
    }


def rating_calibration(ratings, defaults, expected_pd=EXPECTED_PD):
    """Observed vs expected default rate per grade.

    A grade is flagged when its observed default rate is more than
    twice the expected PD (or below half of it) with at least 20
    borrowers in the grade, so small-sample noise is not a finding.
    """
    ratings = np.asarray(ratings)
    defaults = np.asarray(defaults)
    rows = []
    for grade in GRADES:
        mask = ratings == grade
        count = int(mask.sum())
        observed = float(defaults[mask].mean()) if count else 0.0
        expected = float(expected_pd[grade])
        flagged = bool(
            count >= 20 and (observed > 2.0 * expected or observed < 0.5 * expected)
        )
        rows.append(
            {
                "grade": grade,
                "count": count,
                "expected_pd": expected,
                "observed_pd": observed,
                "flagged": flagged,
            }
        )
    return rows


def covenant_compliance(df):
    """Covenant tests on the book: DSCR, leverage, liquidity.

    DSCR here is EBITDA / interest expense. A borrower breaches when
    any test fails; the report counts breaches per test and overall.
    """
    dscr = df["ebitda"] / df["interest_expense"]
    breach_dscr = dscr < DSCR_FLOOR
    breach_leverage = df["leverage"] > LEVERAGE_CAP
    breach_liquidity = df["current_ratio"] < CURRENT_RATIO_FLOOR
    any_breach = breach_dscr | breach_leverage | breach_liquidity
    return {
        "n": int(len(df)),
        "dscr_breaches": int(breach_dscr.sum()),
        "leverage_breaches": int(breach_leverage.sum()),
        "liquidity_breaches": int(breach_liquidity.sum()),
        "borrowers_with_any_breach": int(any_breach.sum()),
        "breach_rate": float(any_breach.mean()),
        "breach_flags": any_breach,
    }


def spread_challenge(df, tolerance=0.05):
    """Recompute the spread ratios from raw statement items.

    The rating model consumes spread ratios; this re-derives leverage
    and interest coverage from the underlying financials and flags
    any borrower whose spread ratio does not recompute within
    tolerance. A mismatch means the spread, not the borrower, is
    wrong.
    """
    leverage_recomputed = df["total_debt"] / df["ebitda"]
    coverage_recomputed = df["ebitda"] / df["interest_expense"]
    leverage_gap = (leverage_recomputed - df["leverage"]).abs()
    coverage_gap = (coverage_recomputed - df["interest_coverage"]).abs()
    mismatch = (leverage_gap > tolerance) | (coverage_gap > tolerance)
    return {
        "n": int(len(df)),
        "mismatches": int(mismatch.sum()),
        "max_leverage_gap": float(leverage_gap.max()),
        "max_coverage_gap": float(coverage_gap.max()),
        "mismatch_flags": mismatch,
    }


def projection_validation(base_dscr, downside_dscr, actual_dscr):
    """Do base/downside projections bound what actually happened?

    A sound projection pair has the base case close to actual and the
    downside case at or below actual for most borrowers: the downside
    is meant to be the bad case, not the typical case.
    """
    base = np.asarray(base_dscr, dtype=float)
    downside = np.asarray(downside_dscr, dtype=float)
    actual = np.asarray(actual_dscr, dtype=float)
    return {
        "n": int(len(actual)),
        "base_mae": float(np.mean(np.abs(base - actual))),
        "downside_coverage": float(np.mean(downside <= actual)),
        "downside_below_actual_pct": float(100.0 * np.mean(downside <= actual)),
        "base_within_10pct": float(np.mean(np.abs(base - actual) <= 0.10 * actual)),
    }


def credit_validation_report(df, expected_pd=EXPECTED_PD):
    """Full credit risk-rating validation pack for one borrower book."""
    rank = rating_rank_order(df["risk_rating"], df["defaulted"])
    calib = rating_calibration(df["risk_rating"], df["defaulted"], expected_pd)
    cov = covenant_compliance(df)
    spread = spread_challenge(df)
    flagged_grades = [row["grade"] for row in calib if row["flagged"]]
    verdict = "PASS"
    if rank["roc_auc"] < 0.70 or rank["ks"] < 0.30:
        verdict = "FAIL"
    elif flagged_grades or cov["breach_rate"] > 0.50:
        verdict = "CONDITIONAL"
    return {
        "verdict": verdict,
        "rank_order": rank,
        "calibration": calib,
        "flagged_grades": flagged_grades,
        "covenants": {k: v for k, v in cov.items() if k != "breach_flags"},
        "spread": {k: v for k, v in spread.items() if k != "mismatch_flags"},
    }
