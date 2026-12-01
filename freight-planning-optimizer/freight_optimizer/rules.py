"""Business-rules engine: decides whether a carrier option may carry a shipment.

Rules are small, named, independently testable checks. The optimizer only
scores options that pass every rule, so a plan can never violate a hard
constraint. Each rejection carries the rule name so planners see why an
option was skipped.
"""
from __future__ import annotations

from .models import CarrierOption, Shipment


def check_lane(option: CarrierOption, shipment: Shipment) -> str | None:
    if option.origin != shipment.origin or option.destination != shipment.destination:
        return "lane-mismatch"
    return None


def check_service_level(option: CarrierOption, shipment: Shipment) -> str | None:
    if shipment.service_level not in option.service_levels:
        return "service-level-not-offered"
    return None


def check_capacity(option: CarrierOption, shipment: Shipment, remaining_lb: float) -> str | None:
    if shipment.weight_lb > remaining_lb:
        return "insufficient-capacity"
    return None


def check_hazmat(option: CarrierOption, shipment: Shipment) -> str | None:
    if shipment.hazmat and not option.hazmat_ok:
        return "hazmat-not-allowed"
    return None


def check_transit(option: CarrierOption, shipment: Shipment) -> str | None:
    # Expedited shipments must arrive within 2 days on the chosen option.
    if shipment.service_level == "expedited" and option.transit_days > 2:
        return "transit-too-slow-for-expedited"
    return None


RULES = (check_lane, check_service_level, check_capacity, check_hazmat, check_transit)


def evaluate(option: CarrierOption, shipment: Shipment, remaining_lb: float) -> list[str]:
    """Return the list of violated rule names (empty means eligible)."""
    violations = []
    for rule in RULES:
        if rule is check_capacity:
            result = rule(option, shipment, remaining_lb)
        else:
            result = rule(option, shipment)
        if result is not None:
            violations.append(result)
    return violations
