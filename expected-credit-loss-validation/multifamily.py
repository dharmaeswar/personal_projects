"""Multifamily mortgage credit-risk modelling and validation.

Standard library only. Extends the ECL toolkit to the multifamily
mortgage book — the Freddie Mac Multifamily Modelling domain:

- PD from debt-service coverage ratio (DSCR) and loan-to-value (LTV)
  through a logistic mapping: weak coverage and high leverage raise PD.
- LGD from LTV: the loan is secured by the property, so higher LTV means
  less equity cushion and a larger loss given default.
- Lifetime PD from the annual PD over the loan term (constant-hazard
  survival curve), and lifetime ECL = PD x LGD x EAD.
- A 10-grade internal risk rating mapped from annual PD.
- Monte Carlo portfolio simulation with a one-factor Gaussian copula:
  each loan's lifetime PD sets a default threshold on a latent factor,
  a common market factor plus an idiosyncratic shock drive the factor,
  and the simulated loss distribution gives expected loss and economic
  capital (99.9% VaR less expected loss). Correlated defaults in the
  tail are what make economic capital larger than expected loss.
- Back-test of predicted ECL against the simulated mean loss, and a
  DSCR-only challenger PD model benchmarked on the same realised
  defaults.

All draws come from seeded ``random.Random`` instances, so results are
repeatable. The loans, NOI shocks and losses are synthetic — this is a
modelling-methods demo, not Freddie Mac portfolio data.
"""

import math
import random
import statistics
from dataclasses import dataclass

# Logistic PD mapping: PD = 1 / (1 + exp(-z)),
# z = PD_INTERCEPT + PD_DSCR_COEF * (1.25 - dscr) + PD_LTV_COEF * (ltv - 0.65).
# At DSCR 1.25 / LTV 0.65 the annual PD is ~1.8%; at DSCR 0.90 / LTV 0.85
# it is ~20%; at DSCR 1.60 / LTV 0.55 it is ~0.3%.
PD_INTERCEPT = -4.0
PD_DSCR_COEF = 3.0
PD_LTV_COEF = 8.0
PD_REFERENCE_DSCR = 1.25
PD_REFERENCE_LTV = 0.65

# LGD: secured by the property; (LTV - 0.50) * 1.5, floored and capped.
LGD_FLOOR = 0.05
LGD_CAP = 0.85
LGD_LTV_OFFSET = 0.50
LGD_LTV_COEF = 1.5

# Default in simulation: the latent factor falls below the threshold
# implied by the loan's lifetime PD (one-factor Gaussian copula).
# ASSET_CORRELATION is the shared market-factor loading (Vasicek-style).
ASSET_CORRELATION = 0.15

# Risk-rating master scale: upper PD bound per grade (grades 1-10).
GRADE_PD_LIMITS = [0.001, 0.002, 0.005, 0.01, 0.02, 0.04, 0.07, 0.10, 0.15]

# Back-test coverage tolerance, same band as the ECL module.
COVERAGE_LOW = 0.80
COVERAGE_HIGH = 1.25
TOP10_ECL_SHARE_LIMIT = 0.50
# Monitoring tolerance: economic capital above 15% of balance is flagged
# for review. (A lumpy multifamily book with correlated defaults can
# carry ~10% economic capital at 99.9% without being mis-modelled.)
EC_RATIO_LIMIT = 0.15

PROPERTY_TYPES = [
    "Garden apartments",
    "Mid-rise",
    "High-rise",
    "Student housing",
    "Senior housing",
    "Affordable",
]


@dataclass
class MultifamilyLoan:
    """One multifamily mortgage loan.

    balance is the exposure at default (EAD). dscr is the debt-service
    coverage ratio (NOI / debt service); ltv is loan-to-value at
    origination. term_years is the remaining loan term.
    """

    loan_id: str
    balance: float
    dscr: float
    ltv: float
    term_years: int
    property_type: str = "Garden apartments"

    def __post_init__(self):
        if self.balance < 0:
            raise ValueError("balance (EAD) must be non-negative")
        if self.dscr <= 0:
            raise ValueError("dscr must be positive")
        if not 0.0 < self.ltv <= 1.0:
            raise ValueError(f"ltv must be in (0, 1], got {self.ltv}")
        if self.term_years < 1:
            raise ValueError("term_years must be >= 1")
        if self.property_type not in PROPERTY_TYPES:
            raise ValueError(f"unknown property_type {self.property_type!r}")


def pd_from_dscr_ltv(dscr, ltv):
    """Annual probability of default from DSCR and LTV (logistic)."""
    z = (
        PD_INTERCEPT
        + PD_DSCR_COEF * (PD_REFERENCE_DSCR - dscr)
        + PD_LTV_COEF * (ltv - PD_REFERENCE_LTV)
    )
    return 1.0 / (1.0 + math.exp(-z))


def lgd_from_ltv(ltv):
    """Loss given default from LTV (secured recovery)."""
    lgd = (ltv - LGD_LTV_OFFSET) * LGD_LTV_COEF
    return max(LGD_FLOOR, min(LGD_CAP, lgd))


def lifetime_pd(pd_annual, term_years):
    """Cumulative PD over the term under a constant annual hazard."""
    return min(0.95, 1.0 - (1.0 - pd_annual) ** term_years)


def risk_grade(pd_annual):
    """Internal risk rating, grade 1 (strongest) to 10 (weakest)."""
    for i, limit in enumerate(GRADE_PD_LIMITS):
        if pd_annual <= limit:
            return i + 1
    return 10


def loan_ecl(loan):
    """Lifetime ECL and risk metrics for one multifamily loan."""
    pd_annual = pd_from_dscr_ltv(loan.dscr, loan.ltv)
    pd_life = lifetime_pd(pd_annual, loan.term_years)
    lgd = lgd_from_ltv(loan.ltv)
    return {
        "pd_annual": pd_annual,
        "pd_lifetime": pd_life,
        "lgd": lgd,
        "ead": loan.balance,
        "ecl": pd_life * lgd * loan.balance,
        "grade": risk_grade(pd_annual),
    }


def generate_multifamily_portfolio(n=200, seed=123):
    """Generate n synthetic multifamily loans. Deterministic per seed."""
    rng = random.Random(seed)
    loans = []
    for i in range(n):
        roll = rng.random()
        if roll < 0.10:
            # Weak tail: thin coverage, high leverage.
            dscr = round(rng.uniform(0.95, 1.10), 3)
            ltv = round(rng.uniform(0.75, 0.85), 3)
        elif roll < 0.30:
            dscr = round(rng.uniform(1.10, 1.25), 3)
            ltv = round(rng.uniform(0.65, 0.78), 3)
        else:
            dscr = round(rng.uniform(1.25, 1.65), 3)
            ltv = round(rng.uniform(0.55, 0.70), 3)
        balance = round(rng.uniform(2_000_000, 60_000_000), 2)
        loans.append(
            MultifamilyLoan(
                loan_id=f"MF-{i + 1:04d}",
                balance=balance,
                dscr=dscr,
                ltv=ltv,
                term_years=rng.choice([5, 7, 10]),
                property_type=rng.choice(PROPERTY_TYPES),
            )
        )
    return loans


def simulate_realised_defaults(loans, seed=7):
    """One realised default draw: each loan defaults with prob. pd_lifetime.

    Returns {loan_id: realised loss}. Seeded, so results are repeatable.
    """
    rng = random.Random(seed)
    realised = {}
    for loan in loans:
        metrics = loan_ecl(loan)
        if rng.random() < metrics["pd_lifetime"]:
            realised[loan.loan_id] = round(loan.balance * metrics["lgd"], 2)
        else:
            realised[loan.loan_id] = 0.0
    return realised


def simulate_portfolio_losses(loans, n_scenarios=2000, seed=99):
    """Monte Carlo portfolio loss distribution (one-factor Gaussian copula).

    Each loan defaults when its latent factor falls below the threshold
    implied by its lifetime PD. The factor mixes a common market shock
    (asset correlation 0.15) with an idiosyncratic shock, so defaults
    cluster in bad scenarios and the loss distribution has a real tail.
    Returns the list of scenario total losses, in dollars.
    """
    rng = random.Random(seed)
    normal = statistics.NormalDist()
    thresholds = [
        normal.inv_cdf(loan_ecl(loan)["pd_lifetime"]) for loan in loans
    ]
    lgds = [lgd_from_ltv(loan.ltv) for loan in loans]
    balances = [loan.balance for loan in loans]
    rho = math.sqrt(ASSET_CORRELATION)
    idio = math.sqrt(1.0 - ASSET_CORRELATION)
    losses = []
    for _ in range(n_scenarios):
        common = rng.gauss(0.0, 1.0)
        total = 0.0
        for threshold, lgd, balance in zip(thresholds, lgds, balances):
            factor = rho * common + idio * rng.gauss(0.0, 1.0)
            if factor < threshold:
                total += balance * lgd
        losses.append(round(total, 2))
    return losses


def economic_capital(losses, confidence=0.999):
    """Economic capital: VaR at the confidence level less expected loss."""
    if not losses:
        return 0.0
    ordered = sorted(losses)
    index = min(len(ordered) - 1, int(confidence * len(ordered)))
    var = ordered[index]
    expected = sum(losses) / len(losses)
    return max(0.0, var - expected)


def challenger_pd(dscr):
    """Challenger PD model: DSCR only, no LTV term.

    Benchmarks whether LTV adds predictive value over coverage alone.
    """
    z = PD_INTERCEPT + PD_DSCR_COEF * (PD_REFERENCE_DSCR - dscr)
    return 1.0 / (1.0 + math.exp(-z))


def benchmark_pd(loans, realised):
    """Benchmark primary (DSCR + LTV) vs challenger (DSCR-only) PD model.

    Scores each model by mean absolute error between its lifetime PD and
    the realised default indicator (1 = defaulted, 0 = survived).
    """
    primary_errors = []
    challenger_errors = []
    for loan in loans:
        metrics = loan_ecl(loan)
        defaulted = 1.0 if realised.get(loan.loan_id, 0.0) > 0 else 0.0
        chal_lifetime = lifetime_pd(challenger_pd(loan.dscr), loan.term_years)
        primary_errors.append(abs(metrics["pd_lifetime"] - defaulted))
        challenger_errors.append(abs(chal_lifetime - defaulted))
    n = len(loans) or 1
    primary_mae = sum(primary_errors) / n
    challenger_mae = sum(challenger_errors) / n
    return {
        "primary_mae": primary_mae,
        "challenger_mae": challenger_mae,
        "winner": "primary" if primary_mae <= challenger_mae else "challenger",
        "mae_gap": abs(primary_mae - challenger_mae),
    }


def multifamily_validation_report(loans, losses, realised=None):
    """Validation report for the multifamily book.

    Totals, lifetime ECL, simulated expected loss and economic capital,
    grade distribution, concentration, back-test coverage of predicted
    ECL against the simulated mean loss, and a PASS/FAIL verdict.
    """
    metrics = [loan_ecl(loan) for loan in loans]
    total_balance = sum(loan.balance for loan in loans)
    total_ecl = sum(m["ecl"] for m in metrics)
    expected_loss = sum(losses) / len(losses) if losses else 0.0
    capital = economic_capital(losses)
    coverage = total_ecl / expected_loss if expected_loss > 0 else float("inf")

    grades = {}
    for m in metrics:
        grades[m["grade"]] = grades.get(m["grade"], 0) + 1
    ranked = sorted(metrics, key=lambda m: m["ecl"], reverse=True)
    top10_ecl = sum(m["ecl"] for m in ranked[:10])
    top10_share = top10_ecl / total_ecl if total_ecl else 0.0
    # Herfindahl index of ECL concentration.
    hhi = sum((m["ecl"] / total_ecl) ** 2 for m in metrics) if total_ecl else 0.0

    flags = []
    if not (COVERAGE_LOW <= coverage <= COVERAGE_HIGH):
        flags.append(f"coverage_ratio {coverage:.2f} outside [0.80, 1.25]")
    if top10_share > TOP10_ECL_SHARE_LIMIT:
        flags.append(f"top10_ecl_share {top10_share:.1%} above 50% limit")
    if capital / total_balance > EC_RATIO_LIMIT:
        flags.append(
            f"economic_capital {capital / total_balance:.1%} of balance "
            f"above {EC_RATIO_LIMIT:.0%}"
        )
    bench = None
    if realised is not None:
        bench = benchmark_pd(loans, realised)
    return {
        "total_loans": len(loans),
        "total_balance": total_balance,
        "total_ecl": total_ecl,
        "expected_loss": expected_loss,
        "economic_capital": capital,
        "capital_ratio": capital / total_balance if total_balance else 0.0,
        "coverage_ratio": coverage,
        "grade_distribution": grades,
        "top10_ecl_share": top10_share,
        "hhi": hhi,
        "benchmark": bench,
        "flags": flags,
        "verdict": "FAIL" if flags else "PASS",
    }
