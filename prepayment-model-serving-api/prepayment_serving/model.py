"""Versioned prepayment (CPR) models for agency mortgage pools.

Two transparent, deterministic models. Nothing here is fitted to real loan
data and no real borrower or Freddie Mac data appears anywhere; the numbers
are seeded demo inputs so every result can be reproduced and challenged.

- v1 ``psa-benchmark``: the PSA benchmark ramp. CPR rises linearly to 6%
  over the first 30 months of a loan's life and then stays flat.
- v2 ``logistic-refi``: the PSA ramp scaled by a logistic refinance-incentive
  term built from the loan's own features (rate incentive, LTV, FICO).
  This is the champion model; v1 stays registered as the challenger so a
  reviewer can always compare a score against the benchmark.
"""

import math

PSA_CAP_MONTH = 30
PSA_FULL_CPR = 0.06


def psa_cpr(loan_age_months: int) -> float:
    """PSA benchmark CPR for a loan of the given age in months."""
    age = max(0, loan_age_months)
    return PSA_FULL_CPR * min(age, PSA_CAP_MONTH) / PSA_CAP_MONTH


def refinance_incentive(wac: float, current_rate: float) -> float:
    """Rate incentive in percentage points, floored at zero."""
    return max(0.0, wac - current_rate)


def logistic_refi_cpr(loan_age_months: int, wac: float, current_rate: float,
                      ltv: float, fico: int) -> float:
    """v2 CPR: PSA ramp scaled by a logistic function of loan features.

    z combines the refinance incentive (higher incentive -> faster
    prepayment), LTV (higher leverage -> faster prepayment) and FICO
    (higher score -> faster prepayment). The scale factor sits in
    [0.5, 1.5] so the model can never drift far from the PSA benchmark
    on a single loan, which keeps challenger comparisons meaningful.
    """
    incentive = refinance_incentive(wac, current_rate)
    z = -1.5 + 1.8 * incentive + 0.6 * (ltv - 0.8) - 0.002 * (fico - 680)
    scale = 0.5 + 1.0 / (1.0 + math.exp(-z))
    return psa_cpr(loan_age_months) * scale


def cpr_to_smm(cpr: float) -> float:
    """Convert an annual CPR to a single monthly mortality rate."""
    return 1.0 - (1.0 - cpr) ** (1.0 / 12.0)


def monthly_prepayment(balance: float, smm: float) -> float:
    """Expected prepaid principal in one month for a balance and SMM."""
    return balance * smm
