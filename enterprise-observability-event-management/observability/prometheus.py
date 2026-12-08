"""Prometheus exposition-format exporter for SLI / SLO metrics (SRE / Ally JD).

Renders the project's SLO, burn-rate and capacity numbers as Prometheus
text-format exposition (HELP / TYPE / gauge lines) so a Grafana dashboard
could chart them. This is a local formatter over synthetic data only:
no Prometheus server is scraped, no Grafana instance is called, and no
production metric is exported. Metric names follow Prometheus naming
rules (lowercase, underscores, _total avoided for gauges).
"""
from __future__ import annotations


def _gauge(name: str, help_text: str, value: float, labels: str = "") -> str:
    label_part = f"{{{labels}}}" if labels else ""
    return (f"# HELP {name} {help_text}\n"
            f"# TYPE {name} gauge\n"
            f"{name}{label_part} {value}\n")


def render_slo_metrics(service: str, availability_pct: float,
                       error_budget_remaining_pct: float,
                       burn_rate_30m: float) -> str:
    """Prometheus exposition text for one service's reliability metrics."""
    labels = f'service="{service}"'
    out = []
    out.append(_gauge("service_availability_ratio",
                      "Share of successful requests as a ratio 0-1.",
                      round(availability_pct / 100.0, 4), labels))
    out.append(_gauge("service_error_budget_remaining_ratio",
                      "Remaining error budget as a ratio 0-1; negative means exhausted.",
                      round(error_budget_remaining_pct / 100.0, 4), labels))
    out.append(_gauge("service_error_budget_burn_rate",
                      "Error-budget burn rate over the last 30 minutes; 1.0 is exactly on budget.",
                      burn_rate_30m, labels))
    return "".join(out)


def render_capacity_metrics(service: str, resource: str, current_pct: float,
                            headroom_pct: float,
                            days_to_saturation: float | None) -> str:
    """Prometheus exposition text for one service's capacity forecast."""
    labels = f'service="{service}",resource="{resource}"'
    out = []
    out.append(_gauge("service_resource_utilization_ratio",
                      "Current resource utilization as a ratio 0-1.",
                      round(current_pct / 100.0, 4), labels))
    out.append(_gauge("service_resource_headroom_ratio",
                      "Headroom to the saturation threshold as a ratio 0-1.",
                      round(headroom_pct / 100.0, 4), labels))
    days = -1.0 if days_to_saturation is None else days_to_saturation
    out.append(_gauge("service_days_to_saturation",
                      "Forecast days until the saturation threshold; -1 means no upward trend.",
                      days, labels))
    return "".join(out)
