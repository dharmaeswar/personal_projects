"""Observability: Prometheus-format metrics and alert rules for the fleet."""

from __future__ import annotations

from .node import FleetNode, LifecycleState


def render_prometheus_metrics(nodes: list[FleetNode]) -> str:
    """Render fleet metrics in Prometheus text exposition format."""
    lines = [
        "# HELP fleet_nodes_total Nodes in the fleet by lifecycle state",
        "# TYPE fleet_nodes_total gauge",
    ]
    states = {s.value: 0 for s in LifecycleState}
    for node in nodes:
        states[node.state.value] += 1
    for state, count in states.items():
        lines.append(f'fleet_nodes_total{{state="{state}"}} {count}')
    lines += [
        "# HELP fleet_node_gpu_errors_total GPU errors reported per node",
        "# TYPE fleet_node_gpu_errors_total gauge",
        "# HELP fleet_node_gpu_temp_celsius GPU temperature per node",
        "# TYPE fleet_node_gpu_temp_celsius gauge",
        "# HELP fleet_node_heartbeat_age_seconds Seconds since last heartbeat",
        "# TYPE fleet_node_heartbeat_age_seconds gauge",
    ]
    for node in nodes:
        lines.append(f'fleet_node_gpu_errors_total{{node="{node.node_id}"}} {node.gpu_errors}')
        if node.gpu_temp_c is not None:
            lines.append(f'fleet_node_gpu_temp_celsius{{node="{node.node_id}"}} {node.gpu_temp_c}')
        lines.append(f'fleet_node_heartbeat_age_seconds{{node="{node.node_id}"}} {node.heartbeat_age_s}')
    return "\n".join(lines) + "\n"


def evaluate_alerts(nodes: list[FleetNode]) -> list[dict[str, str]]:
    """Evaluate alert rules over the fleet. Returns firing alerts."""
    alerts: list[dict[str, str]] = []
    for node in nodes:
        if node.gpu_temp_c is not None and node.gpu_temp_c > 85:
            alerts.append(
                {"alert": "GpuTemperatureHigh", "severity": "critical",
                 "node": node.node_id, "summary": f"GPU temperature {node.gpu_temp_c}C on {node.node_id}"}
            )
        if node.gpu_errors > 0:
            alerts.append(
                {"alert": "GpuErrorsDetected", "severity": "critical",
                 "node": node.node_id, "summary": f"{node.gpu_errors} GPU errors on {node.node_id}"}
            )
        if node.heartbeat_age_s > 300:
            alerts.append(
                {"alert": "NodeHeartbeatStale", "severity": "critical",
                 "node": node.node_id, "summary": f"no heartbeat for {node.heartbeat_age_s}s on {node.node_id}"}
            )
        if node.disk_free_gb is not None and node.disk_free_gb < 20:
            alerts.append(
                {"alert": "NodeDiskLow", "severity": "warning",
                 "node": node.node_id, "summary": f"disk free {node.disk_free_gb} GB on {node.node_id}"}
            )
        if node.services_down:
            alerts.append(
                {"alert": "NodeServicesDown", "severity": "warning",
                 "node": node.node_id,
                 "summary": f"services down on {node.node_id}: {', '.join(node.services_down)}"}
            )
    return alerts
