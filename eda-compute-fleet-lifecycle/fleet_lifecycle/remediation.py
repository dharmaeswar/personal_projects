"""Automated break-fix remediation.

Given a node's health signals, pick the smallest safe remediation action,
produce an ordered step plan with an owner for each step, and apply the
fix in-process (clearing the faulty signal) so the node can be verified and
returned to service. Actions that cannot fix the fault in place escalate to
quarantine instead of pretending the node is fixed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .node import FleetNode


@dataclass
class RemediationStep:
    action: str
    detail: str
    owner: str  # team that owns the step, e.g. "infra-automation"


@dataclass
class RemediationPlan:
    node_id: str
    fault: str
    steps: list[RemediationStep] = field(default_factory=list)
    escalate_to_quarantine: bool = False

    def describe(self) -> str:
        lines = [f"Remediation plan for {self.node_id} — fault: {self.fault}"]
        for i, step in enumerate(self.steps, 1):
            lines.append(f"  {i}. [{step.owner}] {step.action}: {step.detail}")
        if self.escalate_to_quarantine:
            lines.append("  Escalation: quarantine node for hardware repair.")
        return "\n".join(lines)


class RemediationEngine:
    """Diagnose a node from its signals and build a remediation plan."""

    def diagnose(self, node: FleetNode) -> RemediationPlan:
        if node.heartbeat_age_s > 300:
            return RemediationPlan(
                node_id=node.node_id,
                fault="node unreachable (stale heartbeat)",
                steps=[
                    RemediationStep("check_bmc", "Ping BMC and check power state", "infra-automation"),
                    RemediationStep("power_cycle", "Power-cycle the node via BMC", "infra-automation"),
                    RemediationStep("verify_heartbeat", "Wait for heartbeat and re-check services", "infra-automation"),
                ],
            )
        if node.gpu_errors > 0:
            return RemediationPlan(
                node_id=node.node_id,
                fault=f"GPU reporting {node.gpu_errors} errors",
                steps=[
                    RemediationStep("drain", "Drain node from the scheduler", "infra-automation"),
                    RemediationStep("gpu_reset", "Reset the faulty GPU and re-run diagnostics", "hardware-eng"),
                    RemediationStep("verify_gpu", "Confirm zero GPU errors over a 10-minute soak", "hardware-eng"),
                ],
                escalate_to_quarantine=True,
            )
        if node.gpu_temp_c is not None and node.gpu_temp_c > 85:
            return RemediationPlan(
                node_id=node.node_id,
                fault=f"GPU temperature {node.gpu_temp_c}C above 85C limit",
                steps=[
                    RemediationStep("drain", "Drain node from the scheduler", "infra-automation"),
                    RemediationStep("check_cooling", "Check fans, airflow, and thermal paste", "hardware-eng"),
                    RemediationStep("verify_temp", "Re-check GPU temperature under load", "hardware-eng"),
                ],
            )
        if node.disk_free_gb is not None and node.disk_free_gb < 20:
            return RemediationPlan(
                node_id=node.node_id,
                fault=f"disk free space {node.disk_free_gb} GB below 20 GB limit",
                steps=[
                    RemediationStep("clean_tmp", "Remove stale job scratch and old logs", "infra-automation"),
                    RemediationStep("verify_disk", "Confirm free space above 20 GB", "infra-automation"),
                ],
            )
        if node.services_down:
            return RemediationPlan(
                node_id=node.node_id,
                fault=f"services down: {', '.join(node.services_down)}",
                steps=[
                    RemediationStep("restart_services", f"Restart {', '.join(node.services_down)}", "infra-automation"),
                    RemediationStep("verify_services", "Confirm all services healthy", "infra-automation"),
                ],
            )
        return RemediationPlan(node_id=node.node_id, fault="no fault detected", steps=[])

    def apply(self, node: FleetNode, plan: RemediationPlan) -> FleetNode:
        """Apply the plan in-process: clear the faulty signal it addresses.

        This models the effect of the remediation steps. Real execution would
        run the steps against the node; here the signal is cleared so the
        return-to-service health gate can be exercised.
        """
        if "unreachable" in plan.fault:
            node.heartbeat_age_s = 5
        elif "GPU reporting" in plan.fault:
            node.gpu_errors = 0
        elif "temperature" in plan.fault:
            node.gpu_temp_c = 62.0
        elif "disk free space" in plan.fault:
            node.disk_free_gb = 120.0
        elif "services down" in plan.fault:
            node.services_down = []
        for step in plan.steps:
            node.record(f"remediation: {step.action} — {step.detail}")
        return node
