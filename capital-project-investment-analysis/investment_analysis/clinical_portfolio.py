"""Clinical portfolio decision-intelligence simulation (synthetic data).

Monte Carlo eNPV for staged drug-development programs: phase costs,
success probabilities, launch timing and peak sales are sampled; portfolio
optimization ranks programs by eNPV per unit of remaining cost under a
budget constraint (greedy knapsack). Added Dec 14, 2026 for Biogen
Data Analyst - Decision Intelligence. No real Biogen data.
"""
import random
from dataclasses import dataclass


@dataclass
class Program:
    name: str
    phase_costs: list  # remaining stage costs, $m
    phase_probs: list  # success probability per stage
    years_to_launch: float
    peak_sales: float  # $m/yr at peak
    margin: float = 0.7
    sales_years: int = 10


def cumulative_prob(p):
    out = 1.0
    for q in p.phase_probs:
        out *= q
    return out


def expected_npv(p, discount=0.09):
    """Deterministic risk-adjusted NPV (eNPV), $m."""
    prob = cumulative_prob(p)
    pv_sales = sum(
        p.peak_sales * p.margin / (1 + discount) ** (p.years_to_launch + t)
        for t in range(p.sales_years)
    )
    # Stage costs are spent only if prior stages succeed.
    pv_cost, reach = 0.0, 1.0
    for i, c in enumerate(p.phase_costs):
        pv_cost += reach * c / (1 + discount) ** i
        reach *= p.phase_probs[i]
    return prob * pv_sales - pv_cost


def simulate(p, trials=5000, seed=42, discount=0.09):
    rng = random.Random(seed)
    vals = []
    for _ in range(trials):
        cost, alive = 0.0, True
        for i, c in enumerate(p.phase_costs):
            cost += c / (1 + discount) ** i
            if rng.random() > p.phase_probs[i]:
                alive = False
                break
        sales = 0.0
        if alive:
            peak = p.peak_sales * rng.triangular(0.6, 1.5, 1.0)
            launch = max(0.5, p.years_to_launch + rng.triangular(-1, 2, 0))
            sales = sum(
                peak * p.margin / (1 + discount) ** (launch + t)
                for t in range(p.sales_years)
            )
        vals.append(sales - cost)
    vals.sort()
    n = len(vals)
    return {
        "mean": sum(vals) / n,
        "p10": vals[int(0.10 * n)],
        "p50": vals[int(0.50 * n)],
        "p90": vals[int(0.90 * n)],
        "prob_positive": sum(v > 0 for v in vals) / n,
    }


def optimize_portfolio(programs, budget, discount=0.09):
    """Greedy budget-constrained selection by eNPV per remaining cost."""
    ranked = sorted(
        programs,
        key=lambda p: expected_npv(p, discount) / max(sum(p.phase_costs), 1e-9),
        reverse=True,
    )
    chosen, spent = [], 0.0
    for p in ranked:
        c = sum(p.phase_costs)
        if expected_npv(p, discount) > 0 and spent + c <= budget:
            chosen.append(p.name)
            spent += c
    return {"chosen": chosen, "spent": spent,
            "total_enpv": sum(expected_npv(p, discount) for p in programs
                              if p.name in chosen)}


def demo_programs():
    return [
        Program("Neuro-A", [40, 90, 180], [0.7, 0.5, 0.65], 4.0, 900),
        Program("Neuro-B", [25, 60], [0.6, 0.55], 3.0, 500),
        Program("Rare-C", [15, 35, 80], [0.8, 0.6, 0.7], 5.0, 650),
        Program("Immune-D", [50, 120], [0.45, 0.5], 3.5, 1100),
    ]


if __name__ == "__main__":
    for p in demo_programs():
        s = simulate(p)
        print(p.name, "eNPV %.1f" % expected_npv(p),
              "sim mean %.1f P(>0) %.2f" % (s["mean"], s["prob_positive"]))
    print(optimize_portfolio(demo_programs(), budget=500))
