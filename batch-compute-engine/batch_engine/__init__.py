"""Batch compute engine: a custom scheduler and execution engine for millions
of batch tasks, built on Kubernetes-style node primitives.

Modules: tasks (lifecycle), scheduler (fair-share + bin-packing + preemption),
cluster (heartbeats, failure isolation), locks (leases + throttling),
engine (admission/scheduling/execution loop), sdk (Python client),
monitoring (Prometheus metrics + alerts), simtest (AV2O-style simulation
test harness), autoscaler (Karpenter-style provisioning + consolidation),
slo (queue-wait and placement-success objectives).
"""

from .engine import Engine
from .sdk import BatchSDK

__all__ = ["Engine", "BatchSDK"]
