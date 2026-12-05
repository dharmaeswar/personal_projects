"""Demo: run one pricing window over seeded synthetic zones/orders."""
import json
import random
from decimal import Decimal

from .budget import BudgetGuard
from .decisions import DecisionStore, make_decision
from .incentives import recommend_boost
from .tips import recommend_tip

ZONES = ["BUF-DOWNTOWN", "BUF-NORTH", "BUF-SOUTH", "BUF-EAST", "BUF-WEST"]


def run_demo(seed=42, hour=18):
    rng = random.Random(seed)
    store = DecisionStore()
    guard = BudgetGuard(contribution_profit=Decimal("5000.00"))
    boosts, orders = [], []
    for zone in ZONES:
        open_orders = rng.randint(4, 30)
        shoppers = rng.randint(2, 12)
        rec = recommend_boost(zone, hour, open_orders, shoppers)
        boosts.append(rec)
    requests = [(b.zone_id, Decimal(b.boost_dollars), b.score)
                for b in boosts if Decimal(b.boost_dollars) > 0]
    allocations = {d.zone_id: d.granted for d in guard.allocate(requests)}
    for i in range(12):
        zone = ZONES[i % len(ZONES)]
        miles = round(rng.uniform(1.0, 9.0), 1)
        items = rng.randint(3, 28)
        subtotal = Decimal(str(round(rng.uniform(18.0, 120.0), 2)))
        boost = allocations.get(zone, Decimal("0.00"))
        did, pay, replayed = make_decision(store, f"ORD-{i+1:03d}", miles, items, boost)
        tip = recommend_tip(subtotal, Decimal(str(miles)))
        orders.append({"order": pay.order_id, "zone": zone, "decision_id": did,
                       "replayed": replayed, "pay": str(pay.total_pay),
                       "boost": str(boost), "tip": str(tip.suggested_tip)})
    return {"hour": hour, "zones": [b.__dict__ for b in boosts],
            "budget_cap": str(guard.cap), "budget_spent": str(guard.spent),
            "orders": orders}


if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2))
