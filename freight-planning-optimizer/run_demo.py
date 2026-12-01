"""Demo: build a freight plan for 6 synthetic shipments on 3 carrier options.

Run: python run_demo.py
"""
from freight_optimizer.models import CarrierOption, Shipment
from freight_optimizer.optimizer import optimize
from freight_optimizer.workflow import EventLog, transition

SHIPMENTS = [
    Shipment("S-1001", "Chicago, IL", "Dallas, TX", 38000, 22, "standard"),
    Shipment("S-1002", "Chicago, IL", "Dallas, TX", 12000, 8, "expedited"),
    Shipment("S-1003", "Chicago, IL", "Dallas, TX", 44000, 26, "standard"),
    Shipment("S-1004", "Minneapolis, MN", "Kansas City, MO", 25000, 14, "standard"),
    Shipment("S-1005", "Minneapolis, MN", "Kansas City, MO", 9000, 6, "expedited"),
    Shipment("S-1006", "Chicago, IL", "Dallas, TX", 5000, 4, "standard", hazmat=True),
]

OPTIONS = [
    CarrierOption("O-1", "Prairie Line Carriers", "Chicago, IL", "Dallas, TX",
                  2.10, 925, 3, 90000, hazmat_ok=True),
    CarrierOption("O-2", "NorthStar Freight", "Chicago, IL", "Dallas, TX",
                  2.45, 925, 2, 80000),
    CarrierOption("O-3", "Heartland Transport", "Minneapolis, MN", "Kansas City, MO",
                  1.90, 450, 2, 60000),
]


def main() -> None:
    log = EventLog()
    log.subscribe(lambda e: print(f"event: {e.event_type} — {e.detail}"))
    plan = optimize("PLAN-DEMO-1", SHIPMENTS, OPTIONS)
    print("Plan summary:", plan.summary())
    for a in plan.assignments:
        print(f"  {a.shipment_id} -> {a.carrier} ({a.option_id}) "
              f"${a.cost:,.2f}, {a.transit_days}d, utilization {a.utilization:.0%}")
    if plan.unassigned:
        print("  Unassigned:", plan.unassigned)
    transition(plan, "VALIDATED", log)
    transition(plan, "APPROVED", log)
    print("Final status:", plan.status)


if __name__ == "__main__":
    main()
