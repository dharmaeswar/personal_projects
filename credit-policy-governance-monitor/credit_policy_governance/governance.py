"""Governance: highest-balance accounts, provisioning, partner requests.

Three governance duties from the credit policy, each with its own check:

1. Highest-balance accounts — the N largest live accounts are governed:
   each needs a review inside the 90-day cadence, or it is overdue.
2. Provisioning methodology — expected loss (PD x LGD x balance by
   rating) must cover the policy floor rate of balances; the coverage
   ratio is reported, never assumed.
3. Bank-partner policy requests — a request log with due dates and
   status, so a partner's policy question is never answered twice or
   left open past its due date.
"""
from .policy import POLICY
from .portfolio import RATING_PD, RATING_LGD


def top_accounts_review(accounts, policy=None):
    """Review queue for the governed highest-balance accounts."""
    policy = policy or POLICY
    live = sorted((a for a in accounts if not a["charged_off"]),
                  key=lambda a: -a["balance"])
    queue = []
    for rank, a in enumerate(live[:policy["top_accounts_governed"]], start=1):
        overdue = a["last_review_days_ago"] > policy["review_cadence_days"]
        queue.append({
            "rank": rank,
            "account_id": a["account_id"],
            "industry": a["industry"],
            "rating": a["rating"],
            "balance": a["balance"],
            "share_of_portfolio": None,  # filled by caller with totals
            "last_review_days_ago": a["last_review_days_ago"],
            "review_status": "OVERDUE" if overdue else "Current",
        })
    return queue


def provisioning_check(accounts, totals, policy=None):
    """Provisioning methodology check against the policy floor.

    Provision = sum over live accounts of balance x PD(rating) x LGD(rating).
    The floor is the policy floor rate applied to total balances. The
    coverage ratio (provision / floor) must stay at or above 1.00.
    """
    policy = policy or POLICY
    live = [a for a in accounts if not a["charged_off"]]
    by_rating = {}
    provision = 0.0
    for a in live:
        amount = a["balance"] * RATING_PD[a["rating"]] * RATING_LGD[a["rating"]]
        provision += amount
        by_rating[a["rating"]] = by_rating.get(a["rating"], 0.0) + amount
    floor = totals["total_balance"] * policy["provision_floor_rate"]
    coverage = provision / floor if floor else 0.0
    return {
        "provision": round(provision, 2),
        "floor": round(floor, 2),
        "coverage_ratio": round(coverage, 3),
        "adequate": coverage >= 1.0,
        "by_rating": {k: round(v, 2) for k, v in sorted(by_rating.items())},
    }


def partner_requests():
    """Seeded bank-partner policy request log (illustrative, not real)."""
    return [
        {"request_id": "BP-101", "partner": "Bank Partner A", "topic": "Loss-rate target methodology",
         "status": "Answered", "days_open": 4, "due_in_days": 10},
        {"request_id": "BP-102", "partner": "Bank Partner A", "topic": "Concentration limit breach — Software",
         "status": "Open", "days_open": 12, "due_in_days": 3},
        {"request_id": "BP-103", "partner": "Bank Partner B", "topic": "Provisioning floor evidence pack",
         "status": "Open", "days_open": 22, "due_in_days": -2},
        {"request_id": "BP-104", "partner": "Bank Partner B", "topic": "Exception-register export format",
         "status": "Answered", "days_open": 6, "due_in_days": 9},
    ]


def overdue_partner_requests(requests):
    """Open requests past their due date — these need an answer today."""
    return [r for r in requests if r["status"] == "Open" and r["due_in_days"] < 0]
