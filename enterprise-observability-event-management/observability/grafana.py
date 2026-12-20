"""Grafana dashboard + Prometheus alert-rule generators (Home Depot SWE II JD).

The JD asks for meaningful dashboards, logging, alerting and proactive
responses, with Grafana / Prometheus / GCP named in the stack. This module
generates, from the same synthetic SLI/SLO numbers the rest of the project
computes:

- a Grafana dashboard JSON document (importable shape: title, uid, panels
  with PromQL targets over the metrics exported by ``prometheus.py``), and
- Prometheus alerting rules (multi-window burn-rate alerts in the Google
  SRE style: fast burn pages, slow burn tickets) as plain dicts that
  serialise to the YAML rule-file structure.

Honest scope: this is code that *generates* dashboard and rule definitions
over synthetic data. No Grafana or Prometheus server is contacted, and no
production dashboard is claimed.
"""
from __future__ import annotations

# Metrics exported by observability/prometheus.py — panels and alerts may
# only reference these, so a typo fails validation instead of shipping a
# dashboard that charts nothing.
KNOWN_METRICS = {
    "service_availability_ratio",
    "service_error_budget_remaining_ratio",
    "service_error_budget_burn_rate",
    "service_resource_utilization_ratio",
    "service_resource_headroom_ratio",
    "service_days_to_saturation",
}


def _panel(panel_id: int, title: str, expr: str, unit: str,
           x: int, y: int) -> dict:
    return {
        "id": panel_id,
        "type": "timeseries",
        "title": title,
        "gridPos": {"x": x, "y": y, "w": 12, "h": 8},
        "fieldConfig": {"defaults": {"unit": unit}},
        "targets": [{"expr": expr, "legendFormat": "{{service}}"}],
    }


def build_dashboard(services: list[str], slo_target_pct: float = 99.9) -> dict:
    """Grafana dashboard JSON for the fleet's SLI/SLO metrics.

    One row of availability / error-budget panels plus burn-rate and
    capacity panels; every PromQL target is scoped with a ``service``
    label matcher built from ``services`` so the dashboard shows exactly
    the fleet it was generated for.
    """
    if not services:
        raise ValueError("dashboard needs at least one service")
    if not 0 < slo_target_pct < 100:
        raise ValueError("slo_target_pct must be between 0 and 100")
    matcher = "|".join(services)
    panels = [
        _panel(1, "Availability (ratio)",
               f'service_availability_ratio{{service=~"{matcher}"}}',
               "percentunit", 0, 0),
        _panel(2, "Error budget remaining (ratio)",
               f'service_error_budget_remaining_ratio{{service=~"{matcher}"}}',
               "percentunit", 12, 0),
        _panel(3, "Error-budget burn rate (30m)",
               f'service_error_budget_burn_rate{{service=~"{matcher}"}}',
               "short", 0, 8),
        _panel(4, "Resource headroom (ratio)",
               f'service_resource_headroom_ratio{{service=~"{matcher}"}}',
               "percentunit", 12, 8),
        _panel(5, "Days to saturation (-1 = no upward trend)",
               f'service_days_to_saturation{{service=~"{matcher}"}}',
               "d", 0, 16),
    ]
    return {
        "title": f"Service reliability — SLO {slo_target_pct}%",
        "uid": "service-reliability-slo",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "1m",
        "tags": ["slo", "observability"],
        "panels": panels,
    }


def build_alert_rules(fast_burn: float = 14.4, slow_burn: float = 6.0) -> dict:
    """Prometheus alerting rules: fast burn pages, slow burn tickets.

    Thresholds follow the multi-window burn-rate pattern: a burn rate of
    14.4 exhausts a 30-day error budget in ~2 days (page), 6.0 in ~5 days
    (ticket). Each rule carries a runbook annotation so the alert that
    fires tells the responder what to do first.
    """
    if fast_burn <= slow_burn or slow_burn <= 0:
        raise ValueError("need fast_burn > slow_burn > 0")
    return {
        "groups": [{
            "name": "slo-burn-rate",
            "rules": [
                {
                    "alert": "ErrorBudgetFastBurn",
                    "expr": (f"service_error_budget_burn_rate > {fast_burn}"),
                    "for": "5m",
                    "labels": {"severity": "page"},
                    "annotations": {
                        "summary": "{{ $labels.service }} burning error "
                                   "budget fast",
                        "runbook": "Check recent deploys, then the "
                                   "availability panel; roll back first, "
                                   "debug second.",
                    },
                },
                {
                    "alert": "ErrorBudgetSlowBurn",
                    "expr": (f"service_error_budget_burn_rate > {slow_burn}"),
                    "for": "30m",
                    "labels": {"severity": "ticket"},
                    "annotations": {
                        "summary": "{{ $labels.service }} burning error "
                                   "budget slowly",
                        "runbook": "Open a ticket, link the burn-rate "
                                   "panel, and review top error sources "
                                   "within one business day.",
                    },
                },
                {
                    "alert": "ErrorBudgetExhausted",
                    "expr": "service_error_budget_remaining_ratio < 0",
                    "for": "0m",
                    "labels": {"severity": "page"},
                    "annotations": {
                        "summary": "{{ $labels.service }} error budget "
                                   "exhausted",
                        "runbook": "Freeze non-essential releases for the "
                                   "service until availability recovers.",
                    },
                },
            ],
        }],
    }


def validate_dashboard(dashboard: dict) -> list[str]:
    """Return problems with a generated dashboard ([] means valid).

    Checks the invariants a reviewer would: unique panel ids, every
    PromQL target referencing a metric this project actually exports,
    and no overlapping panel grid positions.
    """
    problems: list[str] = []
    panels = dashboard.get("panels", [])
    if not panels:
        problems.append("dashboard has no panels")
    ids = [p["id"] for p in panels]
    if len(ids) != len(set(ids)):
        problems.append("duplicate panel ids")
    seen_pos = set()
    for panel in panels:
        pos = (panel["gridPos"]["x"], panel["gridPos"]["y"])
        if pos in seen_pos:
            problems.append(f"panels overlap at gridPos {pos}")
        seen_pos.add(pos)
        for target in panel.get("targets", []):
            metric = target["expr"].split("{")[0].strip()
            if metric not in KNOWN_METRICS:
                problems.append(
                    f"panel {panel['id']} references unknown metric "
                    f"{metric!r}")
    return problems
