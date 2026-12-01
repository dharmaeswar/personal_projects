"""Greedy freight plan optimizer.

For each shipment (heaviest first, so big loads claim capacity before small
ones), score every rule-eligible carrier option and take the best:

    score = 0.55 * normalized_cost + 0.25 * normalized_transit
            + 0.20 * (1 - utilization)

Cost and transit are normalized against the best (cheapest / fastest)
eligible option for that shipment, so the tradeoff is explicit and the
weights are the documented planning policy, not hidden magic. Capacity is
tracked per option: once an option's remaining capacity is spent, later
shipments see it as ineligible. Shipments with no eligible option land in
``plan.unassigned`` instead of being forced onto a bad option.
"""
from __future__ import annotations

from .models import Assignment, CarrierOption, Plan, Shipment
from .rules import evaluate

COST_WEIGHT = 0.55
TRANSIT_WEIGHT = 0.25
UTILIZATION_WEIGHT = 0.20


def _score(option: CarrierOption, shipment: Shipment, best_cost: float,
           best_transit: int, remaining_lb: float) -> float:
    cost_term = (option.cost_per_mile * option.miles) / best_cost if best_cost else 1.0
    transit_term = option.transit_days / best_transit if best_transit else 1.0
    utilization = shipment.weight_lb / option.capacity_lb if option.capacity_lb else 0.0
    return (COST_WEIGHT * cost_term + TRANSIT_WEIGHT * transit_term
            + UTILIZATION_WEIGHT * (1.0 - utilization))


def optimize(plan_id: str, shipments: list[Shipment],
             options: list[CarrierOption]) -> Plan:
    plan = Plan(plan_id=plan_id)
    remaining = {o.option_id: o.capacity_lb for o in options}
    by_id = {o.option_id: o for o in options}
    # Heaviest first: large loads get first claim on scarce capacity.
    for shipment in sorted(shipments, key=lambda s: s.weight_lb, reverse=True):
        eligible = []
        for option in options:
            if evaluate(option, shipment, remaining[option.option_id]):
                continue
            eligible.append(option)
        if not eligible:
            plan.unassigned.append(shipment.shipment_id)
            continue
        best_cost = min(o.cost_per_mile * o.miles for o in eligible)
        best_transit = min(o.transit_days for o in eligible)
        scored = [
            (_score(o, shipment, best_cost, best_transit, remaining[o.option_id]), o)
            for o in eligible
        ]
        score, option = min(scored, key=lambda pair: pair[0])
        cost = option.cost_per_mile * option.miles
        utilization = shipment.weight_lb / option.capacity_lb
        plan.assignments.append(Assignment(
            shipment_id=shipment.shipment_id,
            option_id=option.option_id,
            carrier=option.carrier,
            cost=round(cost, 2),
            transit_days=option.transit_days,
            utilization=round(utilization, 4),
            score=round(score, 4),
        ))
        remaining[option.option_id] -= shipment.weight_lb
    if plan.assignments:
        plan.total_cost = round(sum(a.cost for a in plan.assignments), 2)
        plan.avg_utilization = round(
            sum(a.utilization for a in plan.assignments) / len(plan.assignments), 4)
        expedited = [s for s in shipments if s.service_level == "expedited"]
        if expedited:
            served = sum(
                1 for s in expedited
                if any(a.shipment_id == s.shipment_id and
                       by_id[a.option_id].transit_days <= 2
                       for a in plan.assignments))
            plan.service_score = round(served / len(expedited), 4)
    return plan
