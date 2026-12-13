"""Strategy & operations scenario model for a synthetic homeowners book.

Frames a pricing/growth/operations question, builds the model from
scratch (no template), and ranks recommendations by expected impact.
All inputs are synthetic and seeded by the caller.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    name: str
    quotes: int
    bind_rate: float        # share of quotes that become policies
    avg_premium: float      # annual premium per policy
    loss_ratio: float       # expected claims / earned premium
    expense_ratio: float    # operating expense / earned premium
    cac_per_policy: float   # acquisition cost per bound policy


def evaluate(s: Scenario) -> dict:
    if s.quotes < 0 or not 0 <= s.bind_rate <= 1:
        raise ValueError("quotes/bind_rate out of range")
    if s.avg_premium <= 0 or s.loss_ratio < 0 or s.expense_ratio < 0:
        raise ValueError("premium/ratios out of range")
    policies = s.quotes * s.bind_rate
    premium = policies * s.avg_premium
    claims = premium * s.loss_ratio
    expenses = premium * s.expense_ratio
    acquisition = policies * s.cac_per_policy
    profit = premium - claims - expenses - acquisition
    return {
        "name": s.name,
        "policies": round(policies, 1),
        "earned_premium": round(premium, 2),
        "expected_claims": round(claims, 2),
        "combined_ratio": round(s.loss_ratio + s.expense_ratio, 4),
        "underwriting_profit": round(profit, 2),
        "profit_per_policy": round(profit / policies, 2) if policies else 0.0,
    }


def rank(scenarios, baseline_name):
    """Rank scenarios vs baseline by profit delta; flag combined ratio > 1."""
    results = {r["name"]: r for r in map(evaluate, scenarios)}
    if baseline_name not in results:
        raise KeyError(baseline_name)
    base = results[baseline_name]["underwriting_profit"]
    ranked = []
    for name, r in results.items():
        if name == baseline_name:
            continue
        ranked.append({
            **r,
            "profit_delta_vs_baseline": round(r["underwriting_profit"] - base, 2),
            "recommend": r["underwriting_profit"] > base and r["combined_ratio"] < 1.0,
        })
    return sorted(ranked, key=lambda r: -r["profit_delta_vs_baseline"])


def sensitivity(s: Scenario, field: str, deltas):
    """One-way sensitivity: profit at each delta applied to one field."""
    out = []
    for d in deltas:
        values = {**s.__dict__, field: getattr(s, field) + d}
        out.append((d, evaluate(Scenario(**values))["underwriting_profit"]))
    return out


def breakeven_bind_rate(s: Scenario) -> float:
    """Bind rate where profit = 0, holding price and ratios fixed."""
    margin_per_policy = s.avg_premium * (1 - s.loss_ratio - s.expense_ratio) - s.cac_per_policy
    if margin_per_policy <= 0:
        return float("inf")  # never breaks even: unit economics negative
    return 0.0  # no fixed costs in this model: any positive volume profits


def funnel_bottleneck(stages: dict) -> str:
    """Name the funnel stage with the lowest step conversion."""
    items = list(stages.items())
    worst, worst_rate = None, 1.0
    for (a, va), (b, vb) in zip(items, items[1:]):
        rate = vb / va if va else 0.0
        if rate < worst_rate:
            worst, worst_rate = f"{a}->{b}", rate
    return worst
