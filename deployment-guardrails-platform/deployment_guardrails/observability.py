"""SLO tracking and Prometheus-format metrics export for the
platform (Datadog / Prometheus / Grafana / Thanos-style
observability): SLI observations are good/total event counts, SLO
compliance is the observed ratio against the target, and the
exporter renders one gauge per service plus its SLO target so the
numbers can be scraped or pasted into a dashboard. The exporter
only formats numbers the caller measured; it sends nothing
anywhere and claims no live Datadog, Prometheus, Grafana or Thanos
integration.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SLIObservation:
    """One service's SLI over a window: good events out of total events."""

    service: str
    good_events: int
    total_events: int
    slo_target: float  # e.g. 0.999 for a 99.9% SLO

    @property
    def ratio(self) -> float:
        """Observed good-event ratio; 1.0 when nothing was observed."""
        if self.total_events == 0:
            return 1.0
        return round(self.good_events / self.total_events, 4)


def slo_compliance(observation: SLIObservation) -> dict:
    """Compare an SLI against its SLO target.

    Returns the ratio, the target, the error budget remaining as a
    percentage of the allowed error rate (100% = no budget spent,
    0% = budget exactly spent, negative = budget exceeded), and
    whether the SLO is met. A window with no events meets the SLO
    by definition: nothing failed.
    """
    if not 0.0 < observation.slo_target < 1.0:
        raise ValueError(f"slo_target must be between 0 and 1, got {observation.slo_target}")
    if observation.good_events < 0 or observation.total_events < 0:
        raise ValueError("event counts must not be negative")
    if observation.good_events > observation.total_events:
        raise ValueError("good_events cannot exceed total_events")
    error_rate = 1.0 - observation.ratio
    allowed_error = 1.0 - observation.slo_target
    budget_remaining = round((allowed_error - error_rate) / allowed_error * 100.0, 1)
    return {
        "service": observation.service,
        "ratio": observation.ratio,
        "slo_target": observation.slo_target,
        "error_budget_remaining_pct": budget_remaining,
        "meets_slo": observation.ratio >= observation.slo_target,
    }


def slo_alert(observation: SLIObservation) -> dict | None:
    """Return an alert dict when an SLI misses its SLO, else None.

    The alert names the service, the observed ratio, the target and
    the budget overspend, so the on-call responder can see at a
    glance how far past the budget the service has gone.
    """
    result = slo_compliance(observation)
    if result["meets_slo"]:
        return None
    return {
        "service": observation.service,
        "severity": "page" if result["error_budget_remaining_pct"] < -100.0 else "ticket",
        "detail": (
            f"{observation.service}: SLI {result['ratio']:.2%} below SLO "
            f"{result['slo_target']:.2%}; error budget "
            f"{result['error_budget_remaining_pct']}% remaining"
        ),
    }


def export_prometheus_text(observations: list[SLIObservation]) -> str:
    """Render SLI ratios and SLO targets as Prometheus text format.

    One gauge per service for the observed ratio and one for the
    target, with the standard HELP/TYPE lines. The text is only a
    rendering of the caller's numbers; nothing is pushed to a
    Prometheus, Datadog, Grafana or Thanos endpoint.
    """
    lines = [
        "# HELP konnect_sli_ratio Observed good-event ratio per service",
        "# TYPE konnect_sli_ratio gauge",
    ]
    for obs in observations:
        lines.append(f'konnect_sli_ratio{{service="{obs.service}"}} {obs.ratio}')
    lines += [
        "# HELP konnect_slo_target SLO target per service",
        "# TYPE konnect_slo_target gauge",
    ]
    for obs in observations:
        lines.append(f'konnect_slo_target{{service="{obs.service}"}} {obs.slo_target}')
    return "\n".join(lines) + "\n"
