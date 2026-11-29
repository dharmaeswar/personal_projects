"""Prometheus-format metrics export and Alertmanager-style alert rules.

The metrics are plain text in Prometheus exposition format, the same shape
a node exporter / DCGM-style exporter would emit. Alert rules are simple
threshold rules evaluated over a snapshot; a firing alert names the rule,
the severity, and the affected nodes, like an Alertmanager alert.
"""

from __future__ import annotations

from dataclasses import dataclass

from .node import ClusterSnapshot

# Alert thresholds, stated so a reviewer can see them. Demo defaults.
GPU_TEMP_ALERT_C = 80.0
GPU_ERROR_ALERT_COUNT = 0
DISK_FREE_ALERT_PCT = 15.0
HEARTBEAT_ALERT_S = 60.0
FAILED_GPU_ALERT_PCT = 5.0


def export_prometheus_metrics(snapshot: ClusterSnapshot) -> str:
    """Render cluster metrics in Prometheus text exposition format."""
    lines: list[str] = []
    lines.append("# HELP cluster_nodes_total Nodes in the cluster snapshot")
    lines.append("# TYPE cluster_nodes_total gauge")
    lines.append(f"cluster_nodes_total {snapshot.node_count}")
    lines.append("# HELP cluster_gpus_total GPUs in the cluster snapshot")
    lines.append("# TYPE cluster_gpus_total gauge")
    lines.append(f"cluster_gpus_total {snapshot.total_gpus}")
    lines.append("# HELP cluster_gpus_failed Failed GPUs in the snapshot")
    lines.append("# TYPE cluster_gpus_failed gauge")
    lines.append(f"cluster_gpus_failed {snapshot.failed_gpus}")
    lines.append("# HELP cluster_gpus_available Healthy GPUs on usable nodes")
    lines.append("# TYPE cluster_gpus_available gauge")
    lines.append(f"cluster_gpus_available {snapshot.available_gpus}")
    for state, count in snapshot.nodes_by_state.items():
        lines.append(
            f'cluster_nodes_by_state{{state="{state}"}} {count}'
        )
    lines.append("# HELP node_gpu_temperature_celsius GPU temperature")
    lines.append("# TYPE node_gpu_temperature_celsius gauge")
    lines.append("# HELP node_gpu_memory_used_percent GPU memory used")
    lines.append("# TYPE node_gpu_memory_used_percent gauge")
    lines.append("# HELP node_disk_free_percent Node disk free")
    lines.append("# TYPE node_disk_free_percent gauge")
    lines.append("# HELP node_cpu_used_percent Node CPU used")
    lines.append("# TYPE node_cpu_used_percent gauge")
    for node in snapshot.nodes:
        for gpu in node.gpus:
            labels = f'node="{node.name}",gpu="{gpu.index}"'
            lines.append(
                f"node_gpu_temperature_celsius{{{labels}}} {gpu.temperature_c}"
            )
            lines.append(
                f"node_gpu_memory_used_percent{{{labels}}} "
                f"{gpu.memory_used_pct:.1f}"
            )
        lines.append(
            f'node_disk_free_percent{{node="{node.name}"}} '
            f"{node.disk_free_pct}"
        )
        lines.append(
            f'node_cpu_used_percent{{node="{node.name}"}} {node.cpu_used_pct}'
        )
    lines.append("")
    return "\n".join(lines)


@dataclass
class Alert:
    rule: str
    severity: str  # warning | critical
    summary: str
    nodes: list[str]


@dataclass
class AlertRule:
    name: str
    severity: str
    description: str

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        raise NotImplementedError


class GpuTemperatureRule(AlertRule):
    def __init__(self) -> None:
        super().__init__(
            "GpuTemperatureHigh", "warning",
            f"any GPU hotter than {GPU_TEMP_ALERT_C:.0f}C",
        )

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        hot = [
            (n.name, g.index, g.temperature_c)
            for n in snapshot.nodes
            for g in n.gpus
            if g.temperature_c > GPU_TEMP_ALERT_C
        ]
        if not hot:
            return None
        nodes = sorted({name for name, _, _ in hot})
        worst = max(temp for _, _, temp in hot)
        return Alert(
            self.name, self.severity,
            f"{len(hot)} GPU(s) above {GPU_TEMP_ALERT_C:.0f}C "
            f"(worst {worst:.0f}C)",
            nodes,
        )


class GpuErrorsRule(AlertRule):
    def __init__(self) -> None:
        super().__init__(
            "GpuErrorsDetected", "critical",
            "any GPU reporting errors",
        )

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        bad = [
            (n.name, g.index)
            for n in snapshot.nodes
            for g in n.gpus
            if g.error_count > GPU_ERROR_ALERT_COUNT
        ]
        if not bad:
            return None
        nodes = sorted({name for name, _ in bad})
        return Alert(
            self.name, self.severity,
            f"{len(bad)} GPU(s) reporting errors",
            nodes,
        )


class DiskSpaceRule(AlertRule):
    def __init__(self) -> None:
        super().__init__(
            "NodeDiskSpaceLow", "warning",
            f"any node with less than {DISK_FREE_ALERT_PCT:.0f}% disk free",
        )

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        low = [
            n.name for n in snapshot.nodes
            if n.disk_free_pct < DISK_FREE_ALERT_PCT
        ]
        if not low:
            return None
        return Alert(
            self.name, self.severity,
            f"{len(low)} node(s) with disk below "
            f"{DISK_FREE_ALERT_PCT:.0f}% free",
            sorted(low),
        )


class NodeDownRule(AlertRule):
    def __init__(self) -> None:
        super().__init__(
            "NodeDown", "critical",
            "any node down or unreachable (stale heartbeat)",
        )

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        down = [
            n.name for n in snapshot.nodes
            if n.state == "down" or n.heartbeat_stale
        ]
        if not down:
            return None
        return Alert(
            self.name, self.severity,
            f"{len(down)} node(s) down or unreachable",
            sorted(down),
        )


class SchedulerDownRule(AlertRule):
    def __init__(self) -> None:
        super().__init__(
            "SchedulerUnresponsive", "critical",
            "workload manager not responding",
        )

    def evaluate(self, snapshot: ClusterSnapshot) -> Alert | None:
        if snapshot.scheduler.responsive:
            return None
        return Alert(
            self.name, self.severity,
            "scheduler is not responding to status queries",
            [],
        )


DEFAULT_RULES: list[AlertRule] = [
    GpuTemperatureRule(),
    GpuErrorsRule(),
    DiskSpaceRule(),
    NodeDownRule(),
    SchedulerDownRule(),
]


def evaluate_alerts(
    snapshot: ClusterSnapshot,
    rules: list[AlertRule] | None = None,
) -> list[Alert]:
    """Evaluate every alert rule and return the firing alerts."""
    active: list[Alert] = []
    for rule in rules or DEFAULT_RULES:
        alert = rule.evaluate(snapshot)
        if alert is not None:
            active.append(alert)
    return active
