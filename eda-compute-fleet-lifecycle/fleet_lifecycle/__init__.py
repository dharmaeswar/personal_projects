"""EDA compute-fleet lifecycle automation.

Models the lifecycle of large GPU/CPU compute fleets used for EDA (chip-design)
workloads: provisioning, cluster enrollment, firmware/OS upgrade rollouts with
canary gates and rollback, and automated break-fix remediation that returns
unhealthy nodes to service.

All data is synthetic and in-process. Nothing here talks to real hardware,
schedulers, or provisioning systems; it models the control-plane logic that
such a platform would run.
"""

from .node import FleetNode, LifecycleState, HardwareProfile
from .lifecycle import LifecycleManager, IllegalTransitionError
from .upgrades import UpgradeRollout, RolloutResult
from .remediation import RemediationEngine, RemediationPlan
from .telemetry import render_prometheus_metrics, evaluate_alerts

__all__ = [
    "FleetNode",
    "LifecycleState",
    "HardwareProfile",
    "LifecycleManager",
    "IllegalTransitionError",
    "UpgradeRollout",
    "RolloutResult",
    "RemediationEngine",
    "RemediationPlan",
    "render_prometheus_metrics",
    "evaluate_alerts",
]
