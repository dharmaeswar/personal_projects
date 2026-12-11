"""Credit Line Increase Program (CLIP) valuations.

Values a credit-line increase on an existing synthetic account the way a
customer-management valuations team would: incremental revolving balance,
interest income, expected charge-offs, funding/operating cost, and the
resulting incremental NPV per account. Two offer policies (conservative
vs aggressive increase) are compared on the same book, and segment NPV
and loss are reported for monitoring. All data is synthetic and seeded.
"""
from .portfolio import score_band
from .strategy import CHAMPION_POLICY, LGD

APR_BY_SEGMENT = CHAMPION_POLICY["apr"]

# Share of a line increase that becomes revolving balance, by segment.
BALANCE_RESPONSE = {"Prime": 0.30, "Near-prime": 0.45, "Subprime": 0.55}
FUNDING_COST_RATE = 0.04      # annual funding cost on incremental balance
OPERATING_COST = 18.0         # annual servicing cost per treated account
DISCOUNT_RATE = 0.08
HORIZON_YEARS = 3

CONSERVATIVE = {"name": "conservative", "increase_rate": 0.10, "cap": 2000.0}
AGGRESSIVE = {"name": "aggressive", "increase_rate": 0.25, "cap": 5000.0}


def eligible(account):
    """CLIP eligibility gates: clean recent history, room to spend."""
    return (
        account["credit_score"] >= 660
        and account["delinquencies"] == 0
        and account["utilization"] < 0.80
        and account["dti"] < 0.45
    )


def offer_increase(account, policy):
    """Line increase offered under a policy (0 if ineligible)."""
    if not eligible(account):
        return 0.0
    return round(min(account["credit_line"] * policy["increase_rate"],
                     policy["cap"]), 2)


def value_increase(account, increase):
    """Incremental NPV of a line increase over the horizon.

    Annual profit = interest on the incremental revolving balance
    - expected charge-offs (PD x LGD x incremental balance)
    - funding cost - operating cost, discounted each year. A zero
    increase values to exactly zero.
    """
    if increase <= 0:
        return {"incremental_balance": 0.0, "annual_profit": 0.0, "npv": 0.0}
    segment = score_band(account["credit_score"])
    balance = increase * BALANCE_RESPONSE[segment]
    interest = balance * APR_BY_SEGMENT[segment]
    expected_loss = account["default_probability"] * LGD * balance
    funding = balance * FUNDING_COST_RATE
    annual = interest - expected_loss - funding - OPERATING_COST
    npv = sum(annual / (1 + DISCOUNT_RATE) ** year
              for year in range(1, HORIZON_YEARS + 1))
    return {
        "incremental_balance": round(balance, 2),
        "interest_income": round(interest, 2),
        "expected_loss": round(expected_loss, 2),
        "annual_profit": round(annual, 2),
        "npv": round(npv, 2),
    }


def run_clip_policy(accounts, policy):
    """Apply a CLIP policy to the book; return totals and segment table."""
    treated = []
    for account in accounts:
        increase = offer_increase(account, policy)
        if increase <= 0:
            continue
        valuation = value_increase(account, increase)
        treated.append({**account, "increase": increase, **valuation})
    segments = {}
    for row in treated:
        seg = segments.setdefault(row["segment"], {
            "accounts": 0, "exposure_granted": 0.0,
            "expected_loss": 0.0, "npv": 0.0})
        seg["accounts"] += 1
        seg["exposure_granted"] += row["increase"]
        seg["expected_loss"] += row["expected_loss"]
        seg["npv"] += row["npv"]
    for seg in segments.values():
        for key in ("exposure_granted", "expected_loss", "npv"):
            seg[key] = round(seg[key], 2)
    total_npv = round(sum(r["npv"] for r in treated), 2)
    exposure = round(sum(r["increase"] for r in treated), 2)
    return {
        "policy": policy["name"],
        "treated_accounts": len(treated),
        "exposure_granted": exposure,
        "total_npv": total_npv,
        "npv_per_account": round(total_npv / len(treated), 2) if treated else 0.0,
        "npv_per_exposure_dollar": round(total_npv / exposure, 4) if exposure else 0.0,
        "segments": segments,
    }


def compare_clip_policies(accounts):
    """Champion/challenger CLIP comparison with a plain recommendation."""
    conservative = run_clip_policy(accounts, CONSERVATIVE)
    aggressive = run_clip_policy(accounts, AGGRESSIVE)
    # Prefer the policy earning more NPV per exposure dollar; total NPV
    # alone would always favour granting more exposure.
    if aggressive["npv_per_exposure_dollar"] > conservative["npv_per_exposure_dollar"]:
        recommendation = "AGGRESSIVE"
    else:
        recommendation = "CONSERVATIVE"
    return {"conservative": conservative, "aggressive": aggressive,
            "recommendation": recommendation}
