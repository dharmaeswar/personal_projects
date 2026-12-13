"""Demo: rank pricing/growth scenarios for a synthetic homeowners book."""
from insurance_loss_cost.strategy_ops import Scenario, evaluate, rank, funnel_bottleneck

scenarios = [
    Scenario("baseline", 10000, 0.20, 1800, 0.65, 0.25, 120),
    Scenario("price+5%", 10000, 0.18, 1890, 0.62, 0.25, 120),
    Scenario("growth push", 14000, 0.20, 1800, 0.68, 0.25, 200),
    Scenario("ops automation", 10000, 0.20, 1800, 0.65, 0.21, 120),
]
for s in scenarios:
    print(evaluate(s))
print("Ranked vs baseline:")
for r in rank(scenarios, "baseline"):
    print(r["name"], r["profit_delta_vs_baseline"], "recommend" if r["recommend"] else "skip")
print("Funnel bottleneck:", funnel_bottleneck(
    {"visits": 100000, "quotes": 20000, "binds": 4000, "renewals": 3400}))
