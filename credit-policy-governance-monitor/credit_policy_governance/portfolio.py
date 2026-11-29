"""Synthetic corporate-card portfolio (seeded, deterministic).

No real company, customer, or account data is used. Every account is
generated from a fixed seed so runs are reproducible.
"""
import random

INDUSTRIES = ["Software", "E-commerce", "Healthcare", "Manufacturing", "Logistics"]
SEGMENTS = ["Startup", "Growth", "Mid-Market", "Enterprise"]
RATINGS = ["A", "B", "C", "D"]  # A = strongest, D = weakest

# Annualised default probability by internal risk rating (policy table).
RATING_PD = {"A": 0.002, "B": 0.008, "C": 0.025, "D": 0.070}
RATING_LGD = {"A": 0.30, "B": 0.35, "C": 0.40, "D": 0.45}


def build_portfolio(n_accounts=120, seed=42):
    """Return a list of account dicts with a planted set of edge cases."""
    rng = random.Random(seed)
    accounts = []
    for i in range(n_accounts):
        industry = INDUSTRIES[i % len(INDUSTRIES)]
        segment = SEGMENTS[i % len(SEGMENTS)]
        rating = rng.choices(RATINGS, weights=[35, 35, 20, 10])[0]
        limit = rng.choice([25_000, 50_000, 100_000, 250_000, 500_000])
        utilisation = min(0.98, max(0.05, rng.gauss(0.45, 0.20)))
        balance = round(limit * utilisation, 2)
        accounts.append({
            "account_id": f"ACC-{1000 + i}",
            "industry": industry,
            "segment": segment,
            "rating": rating,
            "credit_limit": limit,
            "balance": balance,
            "days_past_due": rng.choices([0, 0, 0, 15, 35, 65, 95], weights=[70, 10, 5, 5, 4, 3, 3])[0],
            "last_review_days_ago": rng.randint(5, 180),
            "charged_off": False,
        })
    # Planted edge cases so every policy rule has a live example.
    accounts[0]["balance"] = accounts[0]["credit_limit"] * 1.12  # over limit
    accounts[1]["balance"] = accounts[1]["credit_limit"] * 0.97  # near limit
    accounts[2]["days_past_due"] = 95                            # 90+ DPD, charge-off watch
    accounts[3]["last_review_days_ago"] = 210                    # stale review, top balance
    accounts[3]["balance"] = 480_000.00
    accounts[3]["credit_limit"] = 500_000
    accounts[4]["rating"] = "D"
    accounts[4]["days_past_due"] = 65
    accounts[5]["charged_off"] = True                           # realised loss
    accounts[5]["balance"] = 120_000.00
    return accounts


def portfolio_totals(accounts):
    """Aggregate balances, limits and realised losses for the portfolio."""
    live = [a for a in accounts if not a["charged_off"]]
    total_balance = round(sum(a["balance"] for a in live), 2)
    total_limit = sum(a["credit_limit"] for a in live)
    realised_loss = round(sum(a["balance"] for a in accounts if a["charged_off"]), 2)
    return {
        "accounts": len(live),
        "total_balance": total_balance,
        "total_limit": total_limit,
        "utilisation": round(total_balance / total_limit, 4) if total_limit else 0.0,
        "realised_loss": realised_loss,
    }
