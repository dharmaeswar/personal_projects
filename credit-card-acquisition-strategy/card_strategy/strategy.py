"""Quantitative credit strategies for consumer card acquisition.

Implements the three decisions a Credit Card Risk Analyst owns for a new
account origination strategy: approve or decline, the initial credit line,
and the risk-based price (APR). Every rule is explicit and auditable so a
reviewer can reproduce each decision from the application fields alone.
"""
import math

# Loss given default used for expected-loss and P&L math.
LGD = 0.85

# Champion (current) and challenger (test) policies. The challenger lowers
# the approval cutoff and raises the line factor to test whether more
# near-prime approvals earn more than they lose.
CHAMPION_POLICY = {
    "name": "Champion",
    "cutoff": 660,
    "max_dti": 0.50,
    "max_utilization": 0.90,
    "line_factor": 0.25,
    "line_caps": {"Prime": 25000, "Near-prime": 12000, "Subprime": 5000},
    "apr": {"Prime": 0.1599, "Near-prime": 0.2099, "Subprime": 0.2599},
}

CHALLENGER_POLICY = {
    "name": "Challenger",
    "cutoff": 640,
    "max_dti": 0.50,
    "max_utilization": 0.90,
    "line_factor": 0.28,
    "line_caps": {"Prime": 25000, "Near-prime": 12000, "Subprime": 5000},
    "apr": {"Prime": 0.1599, "Near-prime": 0.2099, "Subprime": 0.2599},
}

MIN_LINE = 1000


def approve(applicant, policy):
    """Approval decision: score cutoff plus DTI and utilisation gates."""
    if applicant["credit_score"] < policy["cutoff"]:
        return False
    if applicant["dti"] > policy["max_dti"]:
        return False
    if applicant["utilization"] > policy["max_utilization"]:
        return False
    return True


def assign_credit_line(applicant, policy):
    """Initial credit line: income-based, capped by risk band, floored."""
    line = applicant["income"] * policy["line_factor"]
    line = min(line, policy["line_caps"][applicant["segment"]])
    line = max(line, MIN_LINE)
    return round(line, 2)


def price_apr(applicant, policy):
    """Risk-based APR by score band: riskier bands pay a higher price."""
    return policy["apr"][applicant["segment"]]


def expected_balance(applicant, line):
    """Expected drawn balance: line times the applicant's utilisation."""
    return round(line * applicant["utilization"], 2)


def expected_net_revenue(applicant, line, apr):
    """Expected 12-month net revenue per approved account.

    Interest income on the expected balance, less expected charge-offs
    (balance x default probability x LGD).
    """
    balance = expected_balance(applicant, line)
    interest = balance * apr
    expected_loss = balance * applicant["default_probability"] * LGD
    return round(interest - expected_loss, 2)


def realized_net_revenue(applicant, line, apr):
    """Realised 12-month net revenue: interest, or a charge-off on default."""
    balance = expected_balance(applicant, line)
    if applicant["defaulted"]:
        return round(-balance * LGD, 2)
    return round(balance * apr, 2)


def score_application(applicant, policy):
    """Run one application through the full strategy; return the decision."""
    decision = {
        "applicant_id": applicant["applicant_id"],
        "segment": applicant["segment"],
        "credit_score": applicant["credit_score"],
        "approved": approve(applicant, policy),
    }
    if decision["approved"]:
        line = assign_credit_line(applicant, policy)
        apr = price_apr(applicant, policy)
        decision["credit_line"] = line
        decision["apr"] = apr
        decision["expected_balance"] = expected_balance(applicant, line)
        decision["expected_net_revenue"] = expected_net_revenue(
            applicant, line, apr
        )
        decision["realized_net_revenue"] = realized_net_revenue(
            applicant, line, apr
        )
    else:
        decision["credit_line"] = 0.0
        decision["apr"] = None
        decision["expected_balance"] = 0.0
        decision["expected_net_revenue"] = 0.0
        decision["realized_net_revenue"] = 0.0
    return decision


def run_strategy(applications, policy):
    """Score a whole portfolio under one policy."""
    return [score_application(a, policy) for a in applications]
