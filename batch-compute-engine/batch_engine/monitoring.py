"""Monitoring: Prometheus-format metrics and alert rules for the engine."""
from __future__ import annotations

from .engine import Engine
from .tasks import TaskState


def render_metrics(engine: Engine) -> str:
    """Prometheus text exposition of queue depth, utilization and fairness."""
    lines = []
    counts = engine.counts_by_state()
    for state, count in sorted(counts.items()):
        lines.append(f'batch_tasks{{state="{state}"}} {count}')
    for node in engine.cluster.nodes.values():
        lines.append(f'batch_node_cpu_util{{node="{node.id}"}} {node.cpu_util:.3f}')
        lines.append(f'batch_node_alive{{node="{node.id}"}} {1 if node.alive else 0}')
    tasks = list(engine.tasks.values())
    nodes = list(engine.cluster.nodes.values())
    tenants = sorted({t.tenant for t in tasks})
    for tenant in tenants:
        share = engine.scheduler.dominant_share(tenant, tasks, nodes)
        lines.append(f'batch_tenant_dominant_share{{tenant="{tenant}"}} {share:.3f}')
    lines.append(f"batch_preemptions_total {engine.preemptions}")
    lines.append(f"batch_node_failures_total {engine.node_failures}")
    if engine.autoscaler is not None:
        lines.append(f"batch_nodes_total {len(engine.cluster.nodes)}")
        lines.append(
            f"batch_nodes_provisioned_total {engine.autoscaler.nodes_provisioned}"
        )
        lines.append(f"batch_nodes_removed_total {engine.autoscaler.nodes_removed}")
    if engine.slo is not None:
        lines.append(engine.slo.render_prometheus().rstrip("\n"))
    return "\n".join(lines) + "\n"


def check_alerts(
    engine: Engine,
    queue_depth_threshold: int = 10,
    util_threshold: float = 0.95,
) -> list[str]:
    """Alert rules: deep queues, hot nodes, stale heartbeats, dead nodes."""
    alerts = []
    queued = len(engine.tasks_for(state=TaskState.QUEUED))
    if queued >= queue_depth_threshold:
        alerts.append(f"QUEUE_BACKLOG: {queued} tasks queued (>= {queue_depth_threshold})")
    for node in engine.cluster.nodes.values():
        if node.alive and node.cpu_util >= util_threshold:
            alerts.append(f"NODE_HOT: node {node.id} CPU util {node.cpu_util:.2f}")
        if not node.alive:
            alerts.append(f"NODE_DOWN: node {node.id} is not alive")
    stale = engine.cluster.stale_nodes(engine.now, engine.heartbeat_timeout)
    for node in stale:
        alerts.append(f"HEARTBEAT_STALE: node {node.id} missed heartbeats")
    return alerts
