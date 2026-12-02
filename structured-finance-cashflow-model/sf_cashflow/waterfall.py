"""Structured-finance cash-flow waterfall: priority of payments, triggers,
performance tests.

A deal with senior (A), mezzanine (B) and subordinate (C) tranches plus a
reserve account and a residual (equity) holder. Each month, available funds
flow in strict priority: servicing fee, senior interest, mezzanine interest,
subordinate interest, principal, reserve top-up, residual.

Performance tests run every month:
- OC test: pool balance / senior balance must stay above the OC threshold.
- IC test: interest collections / senior interest due must stay above the
  IC threshold.
- Delinquency / cumulative-loss trigger: cumulative defaults / original
  balance must stay below the trigger level.

While every test passes, principal is paid pro-rata across the tranches.
Once any test fails, principal switches to sequential pay (senior first)
until the tests pass again -- the standard trigger-diversion behaviour.
Unpaid interest is tracked as a shortfall; it is not capitalised.
"""

from dataclasses import dataclass, field


@dataclass
class Tranche:
    name: str
    balance: float
    coupon: float            # annual coupon
    original_balance: float = 0.0
    interest_paid: float = 0.0
    principal_paid: float = 0.0
    interest_shortfall: float = 0.0

    def __post_init__(self):
        if self.original_balance == 0.0:
            self.original_balance = self.balance


@dataclass
class WaterfallParams:
    oc_threshold: float = 1.15      # pool balance / senior balance
    ic_threshold: float = 1.20      # interest collections / senior interest
    loss_trigger: float = 0.10      # cumulative defaults / original balance
    reserve_target_pct: float = 0.01  # reserve target, % of original balance


def default_tranches(pool_balance: float):
    """Standard 70 / 20 / 10 capital structure for a $100mm pool."""
    return [
        Tranche("A", pool_balance * 0.70, 0.045),
        Tranche("B", pool_balance * 0.20, 0.065),
        Tranche("C", pool_balance * 0.10, 0.090),
    ]


def run_waterfall(pool_flows, tranches, params=None):
    """Run the monthly waterfall over pool cash flows.

    Returns (schedule, summary). Schedule is a list of monthly dicts;
    summary aggregates tranche cash, losses, and trigger history.
    """
    params = params or WaterfallParams()
    tranches = [Tranche(t.name, t.balance, t.coupon,
                        original_balance=t.original_balance)
                for t in tranches]
    original_pool = pool_flows[0]["begin_balance"] if pool_flows else 0.0
    reserve_target = original_pool * params.reserve_target_pct
    reserve = 0.0
    cum_defaulted = 0.0
    cum_loss = 0.0
    schedule = []
    first_breach_month = None

    for flow in pool_flows:
        month = flow["month"]
        cum_defaulted += flow["defaulted"]
        cum_loss += flow["loss"]
        available = flow["collections"]

        # --- performance tests (evaluated on this month's figures) ---
        senior = tranches[0]
        senior_interest_due = senior.balance * senior.coupon / 12.0
        oc_ratio = (flow["end_balance"] / senior.balance
                    if senior.balance > 0 else float("inf"))
        ic_ratio = (flow["interest"] / senior_interest_due
                    if senior_interest_due > 0 else float("inf"))
        loss_ratio = cum_defaulted / original_pool if original_pool else 0.0
        oc_pass = oc_ratio >= params.oc_threshold
        ic_pass = ic_ratio >= params.ic_threshold
        trigger_pass = loss_ratio <= params.loss_trigger
        tests_pass = oc_pass and ic_pass and trigger_pass
        if not tests_pass and first_breach_month is None:
            first_breach_month = month

        # --- priority of payments ---
        paid = {"fee": 0.0, "interest": {}, "principal": {},
                "reserve": 0.0, "residual": 0.0}

        def pay(amount):
            nonlocal available
            out = min(amount, available)
            available -= out
            return out

        paid["fee"] = pay(flow["fee"])
        for t in tranches:
            due = t.balance * t.coupon / 12.0
            got = pay(due)
            t.interest_paid += got
            t.interest_shortfall += due - got
            paid["interest"][t.name] = got

        principal_cash = (flow["scheduled_principal"] + flow["prepayment"]
                          + flow["recovered"])
        principal_cash = min(principal_cash, available)
        available -= principal_cash
        if tests_pass:
            # pro-rata principal by current tranche balance
            total = sum(t.balance for t in tranches)
            for t in tranches:
                share = principal_cash * (t.balance / total) if total > 0 else 0.0
                share = min(share, t.balance)
                t.balance -= share
                t.principal_paid += share
                paid["principal"][t.name] = share
        else:
            # sequential pay: senior first
            remaining = principal_cash
            for t in tranches:
                share = min(remaining, t.balance)
                t.balance -= share
                t.principal_paid += share
                paid["principal"][t.name] = share
                remaining -= share

        # reserve top-up, then residual to equity
        top_up = pay(max(reserve_target - reserve, 0.0))
        reserve += top_up
        paid["reserve"] = top_up
        paid["residual"] = available
        available = 0.0

        schedule.append({
            "month": month,
            "pool_balance": flow["end_balance"],
            "collections": flow["collections"],
            "fee": paid["fee"],
            "interest": dict(paid["interest"]),
            "principal": dict(paid["principal"]),
            "reserve": reserve,
            "residual": paid["residual"],
            "oc_ratio": oc_ratio,
            "ic_ratio": ic_ratio,
            "loss_ratio": loss_ratio,
            "tests_pass": tests_pass,
            "tranche_balances": {t.name: t.balance for t in tranches},
        })

    summary = {
        "original_pool": original_pool,
        "cumulative_loss": cum_loss,
        "cumulative_defaulted": cum_defaulted,
        "first_trigger_breach_month": first_breach_month,
        "months_run": len(schedule),
        "tranches": {
            t.name: {
                "original": t.original_balance,
                "ending_balance": t.balance,
                "interest_paid": t.interest_paid,
                "principal_paid": t.principal_paid,
                "interest_shortfall": t.interest_shortfall,
                "total_cash": t.interest_paid + t.principal_paid,
            } for t in tranches
        },
        "total_residual": sum(s["residual"] for s in schedule),
        "total_fees": sum(s["fee"] for s in schedule),
    }
    return schedule, summary


def weighted_average_life(schedule, tranche_name):
    """WAL in years for one tranche, from its monthly principal payments."""
    total_principal = sum(s["principal"].get(tranche_name, 0.0)
                          for s in schedule)
    if total_principal <= 0:
        return 0.0
    weighted = sum(s["month"] / 12.0 * s["principal"].get(tranche_name, 0.0)
                   for s in schedule)
    return weighted / total_principal
