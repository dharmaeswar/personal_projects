"""Synthetic collateral pool cash-flow generation for a structured-finance deal.

All loan data is synthetic and seeded in code. Nothing here describes a real
deal, real borrowers, or real collateral. The pool is a single representative
amortising loan pool: monthly scheduled interest and principal, PSA-driven
prepayments, CDR-driven defaults with a recovery rate, and a servicing fee.
"""

from dataclasses import dataclass


@dataclass
class PoolParams:
    balance: float = 100_000_000.0   # original pool balance ($)
    wac: float = 0.065               # weighted-average coupon (annual)
    term_months: int = 360           # original term (months)
    psa: float = 100.0               # PSA prepayment speed (%)
    cdr: float = 0.02                # annual conditional default rate
    recovery: float = 0.40           # recovery rate on defaulted balance
    servicing_fee_annual: float = 0.0025


def smm_from_cpr(cpr: float) -> float:
    """Single monthly mortality from an annual CPR."""
    return 1.0 - (1.0 - cpr) ** (1.0 / 12.0)


def mdr_from_cdr(cdr: float) -> float:
    """Monthly default rate from an annual CDR."""
    return 1.0 - (1.0 - cdr) ** (1.0 / 12.0)


def cpr_from_psa(month: int, psa: float) -> float:
    """PSA benchmark CPR: ramps to 6% at month 30, scaled by the PSA speed."""
    ramp = min(month / 30.0, 1.0)
    return 0.06 * (psa / 100.0) * ramp


def monthly_payment(balance: float, monthly_rate: float, n: int) -> float:
    """Level monthly payment for a fully amortising loan."""
    if n <= 0:
        return balance
    if monthly_rate == 0:
        return balance / n
    return balance * monthly_rate / (1.0 - (1.0 + monthly_rate) ** -n)


def generate_pool_cashflows(params: PoolParams, months: int = None,
                            cdr: float = None, psa: float = None):
    """Generate monthly collateral cash flows.

    Returns a list of dicts, one per month, with scheduled interest and
    principal, prepayments, defaults, losses, recoveries, fees, and the
    remaining pool balance. Stops early once the pool is fully repaid.
    """
    months = months if months is not None else params.term_months
    cdr = params.cdr if cdr is None else cdr
    psa = params.psa if psa is None else psa
    r = params.wac / 12.0
    pmt = monthly_payment(params.balance, r, params.term_months)
    mdr = mdr_from_cdr(cdr)

    balance = params.balance
    flows = []
    for month in range(1, months + 1):
        if balance <= 0.01:
            break
        interest = balance * r
        sched_principal = min(max(pmt - interest, 0.0), balance)
        after_sched = balance - sched_principal
        smm = smm_from_cpr(cpr_from_psa(month, psa))
        prepay = after_sched * smm
        after_prepay = after_sched - prepay
        defaulted = after_prepay * mdr
        loss = defaulted * (1.0 - params.recovery)
        recovered = defaulted * params.recovery
        fee = balance * params.servicing_fee_annual / 12.0
        ending = after_prepay - defaulted
        flows.append({
            "month": month,
            "begin_balance": balance,
            "interest": interest,
            "scheduled_principal": sched_principal,
            "prepayment": prepay,
            "defaulted": defaulted,
            "loss": loss,
            "recovered": recovered,
            "fee": fee,
            "collections": interest + sched_principal + prepay + recovered,
            "end_balance": ending,
        })
        balance = ending
    return flows
