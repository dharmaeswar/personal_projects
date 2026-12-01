"""Core data model for the freight planning optimizer.

A plan assigns shipments to carrier options on lanes. All data is
synthetic demo data; nothing here describes a real carrier, lane, or
shipment.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Shipment:
    """One load that needs a plan: origin, destination, weight, service need."""

    shipment_id: str
    origin: str
    destination: str
    weight_lb: float
    pallets: int
    service_level: str  # "standard" or "expedited"
    hazmat: bool = False
    customer: str = "demo-customer"


@dataclass(frozen=True)
class CarrierOption:
    """One way a carrier can move freight on a lane, with capacity and cost."""

    option_id: str
    carrier: str
    origin: str
    destination: str
    cost_per_mile: float
    miles: int
    transit_days: int
    capacity_lb: float
    service_levels: tuple = ("standard", "expedited")
    hazmat_ok: bool = False


@dataclass
class Assignment:
    shipment_id: str
    option_id: str
    carrier: str
    cost: float
    transit_days: int
    utilization: float  # shipment weight / option capacity at assignment time
    score: float  # lower is better: weighted cost/service/utilization tradeoff


@dataclass
class Plan:
    plan_id: str
    assignments: list = field(default_factory=list)
    unassigned: list = field(default_factory=list)  # shipment ids with no option
    total_cost: float = 0.0
    avg_utilization: float = 0.0
    service_score: float = 0.0  # 0..1, share of expedited shipments on expedited options
    status: str = "DRAFT"

    def summary(self) -> dict:
        return {
            "plan_id": self.plan_id,
            "status": self.status,
            "assigned": len(self.assignments),
            "unassigned": len(self.unassigned),
            "total_cost": round(self.total_cost, 2),
            "avg_utilization": round(self.avg_utilization, 4),
            "service_score": round(self.service_score, 4),
        }
