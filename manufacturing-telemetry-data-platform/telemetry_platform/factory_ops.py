"""Factory application layer: SPC, MES work orders, config changes, L3 support.

Added Dec 10, 2026 for the Intel Software Application Development Engineer
(JR028988) application: full-stack factory-automation software that
integrates with manufacturing execution systems (MES), ships application /
database releases and configuration changes safely, and supports Level 3
end-user troubleshooting on a 24/7 on-call rotation.

All data is synthetic and local. This module models the shapes of those
workflows; it is not connected to any real fab, MES, or Intel system, and
claims no C#/.NET or semiconductor-manufacturing experience.
"""

from __future__ import annotations

import hashlib
import statistics
from dataclasses import dataclass, field


# ---------------------------------------------------------------- SPC ----

@dataclass
class SpcResult:
    mean: float
    sigma: float
    ucl: float
    lcl: float
    violations: list[dict]


def spc_check(values: list[float], baseline: list[float] | None = None) -> SpcResult:
    """Statistical Process Control check against 3-sigma control limits.

    Limits come from ``baseline`` when given (in-control history), else from
    ``values`` itself. Flags points beyond the limits and runs of 8 points
    on one side of the mean (a standard run rule for process drift).
    """
    if len(values) < 2:
        raise ValueError("SPC needs at least 2 values")
    ref = baseline if baseline else values
    if len(ref) < 2:
        raise ValueError("SPC baseline needs at least 2 values")
    mean = statistics.fmean(ref)
    sigma = statistics.pstdev(ref)
    ucl, lcl = mean + 3 * sigma, mean - 3 * sigma
    violations: list[dict] = []
    for i, v in enumerate(values):
        if v > ucl or v < lcl:
            violations.append({"index": i, "value": v, "rule": "beyond_3sigma"})
    run_side, run_len = 0, 0
    for i, v in enumerate(values):
        side = 1 if v > mean else (-1 if v < mean else 0)
        if side != 0 and side == run_side:
            run_len += 1
        else:
            run_side, run_len = side, 1 if side else 0
        if run_len == 8:
            violations.append({"index": i, "value": v, "rule": "run_of_8"})
    return SpcResult(mean=mean, sigma=sigma, ucl=ucl, lcl=lcl,
                     violations=violations)


# --------------------------------------------------------- MES work orders

WORK_ORDER_FLOW = {
    "CREATED": {"RELEASED", "CANCELLED"},
    "RELEASED": {"IN_PROGRESS", "ON_HOLD", "CANCELLED"},
    "IN_PROGRESS": {"ON_HOLD", "COMPLETED", "SCRAPPED"},
    "ON_HOLD": {"IN_PROGRESS", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
    "SCRAPPED": set(),
}


@dataclass
class WorkOrder:
    order_id: str
    product: str
    quantity: int
    status: str = "CREATED"
    completed_qty: int = 0
    history: list[str] = field(default_factory=list)

    def transition(self, target: str, actor: str) -> None:
        if not actor:
            raise ValueError("actor is required (audit / secure coding)")
        if target not in WORK_ORDER_FLOW[self.status]:
            raise ValueError(f"illegal MES transition {self.status} -> {target}")
        self.history.append(f"{self.status}->{target} by {actor}")
        self.status = target

    def record_completion(self, qty: int) -> None:
        if self.status != "IN_PROGRESS":
            raise ValueError("completions only while IN_PROGRESS")
        if qty <= 0 or self.completed_qty + qty > self.quantity:
            raise ValueError("completed quantity out of range")
        self.completed_qty += qty
        if self.completed_qty == self.quantity:
            self.transition("COMPLETED", actor="mes-auto")


class MesBoard:
    """In-memory MES seam: idempotent work-order creation + status board."""

    def __init__(self) -> None:
        self._orders: dict[str, WorkOrder] = {}
        self._idempotency: dict[str, str] = {}

    def create(self, order_id: str, product: str, quantity: int,
               idempotency_key: str) -> WorkOrder:
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        if idempotency_key in self._idempotency:
            return self._orders[self._idempotency[idempotency_key]]
        if order_id in self._orders:
            raise ValueError(f"duplicate work order {order_id}")
        order = WorkOrder(order_id, product, quantity)
        self._orders[order_id] = order
        self._idempotency[idempotency_key] = order_id
        return order

    def board(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for order in self._orders.values():
            counts[order.status] = counts.get(order.status, 0) + 1
        return counts


# ------------------------------------------------------- config changes ---

@dataclass
class ConfigChange:
    """A manufacturing-system configuration change with a safe release path.

    Ships only with a reason, an approver different from the requester, a
    rollback value, and a checksum of the new config; applying records the
    previous value so rollback restores it exactly.
    """

    system: str
    key: str
    new_value: str
    reason: str
    requester: str
    rollback_value: str
    approver: str | None = None
    applied: bool = False
    previous_value: str | None = None

    @property
    def checksum(self) -> str:
        raw = f"{self.system}|{self.key}|{self.new_value}".encode()
        return hashlib.sha256(raw).hexdigest()[:16]

    def validate(self) -> list[str]:
        problems = []
        if not self.reason.strip():
            problems.append("reason required")
        if not self.rollback_value:
            problems.append("rollback value required")
        if self.approver is None:
            problems.append("approval required")
        elif self.approver == self.requester:
            problems.append("approver must differ from requester")
        return problems

    def apply(self, config: dict[str, str]) -> None:
        problems = self.validate()
        if problems:
            raise ValueError("; ".join(problems))
        self.previous_value = config.get(self.key, self.rollback_value)
        config[self.key] = self.new_value
        self.applied = True

    def rollback(self, config: dict[str, str]) -> None:
        if not self.applied:
            raise ValueError("cannot roll back a change that was not applied")
        config[self.key] = self.previous_value  # type: ignore[assignment]
        self.applied = False


# ------------------------------------------------------------ L3 support --

SLA_MINUTES = {"SEV1": 30, "SEV2": 120, "SEV3": 1440}

RUNBOOKS = {
    "mes_sync_outage": "Check MES queue depth, replay dead letters, verify board counts.",
    "spc_alarm_storm": "Confirm sensor health, compare baseline limits, hold affected lots.",
    "config_release_failure": "Roll back the config change, re-run release checks, notify fab ops.",
    "dashboard_down": "Check API health and cache, fail over to last daily report.",
}


@dataclass
class Incident:
    incident_id: str
    kind: str
    severity: str
    opened_minute: int
    status: str = "detected"
    owner: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in SLA_MINUTES:
            raise ValueError(f"unknown severity {self.severity}")

    @property
    def runbook(self) -> str:
        return RUNBOOKS.get(self.kind, "Gather logs, reproduce, escalate with evidence.")

    def sla_breached(self, now_minute: int) -> bool:
        return (self.status != "resolved"
                and now_minute - self.opened_minute > SLA_MINUTES[self.severity])

    def triage(self, owner: str) -> None:
        if not owner:
            raise ValueError("on-call owner is required")
        self.owner, self.status = owner, "triaged"

    def resolve(self) -> None:
        if self.status == "detected":
            raise ValueError("triage before resolving")
        self.status = "resolved"


def on_call_summary(incidents: list[Incident], now_minute: int) -> dict:
    return {
        "open": sum(1 for i in incidents if i.status != "resolved"),
        "breached": [i.incident_id for i in incidents if i.sla_breached(now_minute)],
        "by_severity": {sev: sum(1 for i in incidents
                                 if i.severity == sev and i.status != "resolved")
                        for sev in SLA_MINUTES},
    }
