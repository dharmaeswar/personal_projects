"""Credit policy as code: the risk appetite statement and its limits.

The policy is data, not prose buried in a document: every limit the
governance monitor enforces lives in POLICY so a change to the policy
is a change to one dict, and every check traces back to a named rule.
"""
POLICY = {
    "version": "2026.11",
    "name": "Corporate Card Credit Policy",
    # Risk appetite statement (board-approved limits).
    "max_portfolio_loss_rate": 0.015,      # realised + expected loss <= 1.50% of balances
    "max_industry_concentration": 0.25,    # no industry above 25% of balances
    "max_single_account_share": 0.05,      # no account above 5% of balances
    "max_utilisation": 0.90,               # utilisation above 90% is an exception
    "review_cadence_days": 90,             # highest-balance accounts reviewed every 90 days
    "top_accounts_governed": 10,           # the 10 highest-balance accounts are governed
    "provision_floor_rate": 0.012,         # provisions must cover >= 1.20% of balances
    "exception_sla_days": 30,              # exceptions must clear or escalate within 30 days
}


def check_appetite(accounts, totals, policy=None):
    """Check the portfolio against the risk appetite statement.

    Returns a list of findings, each naming the rule, the observed value,
    the limit, and whether the appetite is breached.
    """
    policy = policy or POLICY
    live = [a for a in accounts if not a["charged_off"]]
    findings = []

    # Loss rate: realised losses plus expected loss on live balances.
    from .portfolio import RATING_PD, RATING_LGD
    expected_loss = sum(a["balance"] * RATING_PD[a["rating"]] * RATING_LGD[a["rating"]]
                        for a in live)
    loss_rate = ((totals["realised_loss"] + expected_loss) / totals["total_balance"]
                 if totals["total_balance"] else 0.0)
    findings.append({
        "rule": "portfolio_loss_rate",
        "observed": round(loss_rate, 4),
        "limit": policy["max_portfolio_loss_rate"],
        "breached": loss_rate > policy["max_portfolio_loss_rate"],
        "detail": f"realised ${totals['realised_loss']:,.0f} + expected ${expected_loss:,.0f}",
    })

    # Concentration: share of balances per industry.
    by_industry = {}
    for a in live:
        by_industry[a["industry"]] = by_industry.get(a["industry"], 0.0) + a["balance"]
    for industry, balance in sorted(by_industry.items(), key=lambda kv: -kv[1]):
        share = balance / totals["total_balance"] if totals["total_balance"] else 0.0
        findings.append({
            "rule": "industry_concentration",
            "observed": round(share, 4),
            "limit": policy["max_industry_concentration"],
            "breached": share > policy["max_industry_concentration"],
            "detail": f"{industry} holds ${balance:,.0f}",
        })

    # Single-account concentration: the largest live balance.
    largest = max(live, key=lambda a: a["balance"])
    share = largest["balance"] / totals["total_balance"] if totals["total_balance"] else 0.0
    findings.append({
        "rule": "single_account_share",
        "observed": round(share, 4),
        "limit": policy["max_single_account_share"],
        "breached": share > policy["max_single_account_share"],
        "detail": f"{largest['account_id']} holds ${largest['balance']:,.0f}",
    })
    return findings
