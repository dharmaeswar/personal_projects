"""Lifecycle state machine: provision, enroll, drain, remediate, decommission.

Every transition is explicit and validated. An illegal transition raises
IllegalTransitionError instead of silently changing state, so a bad workflow
step can never move a node into an inconsistent state.
"""

from __future__ import annotations

from .node import FleetNode, LifecycleState

# Allowed transitions: current state -> set of next states.
_ALLOWED: dict[LifecycleState, set[LifecycleState]] = {
    LifecycleState.UNPROVISIONED: {LifecycleState.PROVISIONING, LifecycleState.DECOMMISSIONED},
    LifecycleState.PROVISIONING: {LifecycleState.ENROLLED, LifecycleState.QUARANTINED},
    LifecycleState.ENROLLED: {LifecycleState.IN_SERVICE, LifecycleState.QUARANTINED},
    LifecycleState.IN_SERVICE: {
        LifecycleState.DRAINING,
        LifecycleState.REMEDIATING,
        LifecycleState.QUARANTINED,
    },
    LifecycleState.DRAINING: {LifecycleState.REMEDIATING, LifecycleState.IN_SERVICE, LifecycleState.QUARANTINED},
    LifecycleState.REMEDIATING: {LifecycleState.IN_SERVICE, LifecycleState.QUARANTINED, LifecycleState.DECOMMISSIONED},
    LifecycleState.QUARANTINED: {LifecycleState.REMEDIATING, LifecycleState.DECOMMISSIONED},
    LifecycleState.DECOMMISSIONED: set(),
}


class IllegalTransitionError(ValueError):
    """Raised when a lifecycle transition is not allowed from the current state."""


class LifecycleManager:
    """Operates the fleet lifecycle for a set of nodes."""

    def __init__(self, nodes: list[FleetNode] | None = None):
        self.nodes: dict[str, FleetNode] = {n.node_id: n for n in (nodes or [])}

    def add(self, node: FleetNode) -> None:
        self.nodes[node.node_id] = node

    def _move(self, node: FleetNode, target: LifecycleState, event: str) -> FleetNode:
        if target not in _ALLOWED[node.state]:
            raise IllegalTransitionError(
                f"{node.node_id}: cannot move from {node.state.value} to {target.value}"
            )
        node.state = target
        node.record(event)
        return node

    def provision(self, node: FleetNode, os_version: str) -> FleetNode:
        """Start provisioning: install the OS image and base firmware."""
        node.os_version = os_version
        return self._move(node, LifecycleState.PROVISIONING, f"provisioning started (os={os_version})")

    def enroll(self, node: FleetNode, scheduler: str) -> FleetNode:
        """Enroll a provisioned node into the workload scheduler."""
        node.scheduler_enrolled = True
        return self._move(node, LifecycleState.ENROLLED, f"enrolled into scheduler {scheduler}")

    def activate(self, node: FleetNode) -> FleetNode:
        """Mark an enrolled node in service so it can take EDA workloads."""
        return self._move(node, LifecycleState.IN_SERVICE, "in service")

    def drain(self, node: FleetNode, reason: str) -> FleetNode:
        """Drain a node: stop new work, let running jobs finish."""
        return self._move(node, LifecycleState.DRAINING, f"draining: {reason}")

    def start_remediation(self, node: FleetNode, reason: str) -> FleetNode:
        """Move a node into remediation (from in-service or draining)."""
        return self._move(node, LifecycleState.REMEDIATING, f"remediation started: {reason}")

    def return_to_service(self, node: FleetNode) -> FleetNode:
        """Return a remediated node to service, only if it is healthy."""
        if not node.healthy:
            raise IllegalTransitionError(
                f"{node.node_id}: cannot return to service while unhealthy "
                f"(temp={node.gpu_temp_c}, gpu_errors={node.gpu_errors}, "
                f"disk_free={node.disk_free_gb}, services_down={node.services_down})"
            )
        return self._move(node, LifecycleState.IN_SERVICE, "returned to service after remediation")

    def quarantine(self, node: FleetNode, reason: str) -> FleetNode:
        """Quarantine a node that cannot be repaired in place."""
        node.scheduler_enrolled = False
        return self._move(node, LifecycleState.QUARANTINED, f"quarantined: {reason}")

    def decommission(self, node: FleetNode, reason: str) -> FleetNode:
        """Retire a node permanently."""
        node.scheduler_enrolled = False
        return self._move(node, LifecycleState.DECOMMISSIONED, f"decommissioned: {reason}")

    def fleet_summary(self) -> dict[str, int]:
        """Count nodes per lifecycle state."""
        counts: dict[str, int] = {s.value: 0 for s in LifecycleState}
        for node in self.nodes.values():
            counts[node.state.value] += 1
        return counts
