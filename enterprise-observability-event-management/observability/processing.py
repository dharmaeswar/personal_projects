"""Event Management processing: dedup, suppression, correlation, metrics.

Implements the governance the JD describes — dedup by fingerprint,
suppression of known noise, correlation of related events into one
incident using the service topology, and effectiveness measurement
(noise reduction, actionable-alert rate, correlation effectiveness).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .events import Event
from .topology import blast_radius, dependents

SUPPRESSION_WINDOW_MIN = 10
CORRELATION_WINDOW_MIN = 15


@dataclass
class Incident:
    incident_id: str
    root_service: str
    services: list[str]
    severity: str
    first_minute: int
    last_minute: int
    event_count: int
    owner: str
    summary: str


@dataclass
class NoiseReport:
    raw_alerts: int
    after_dedup: int
    after_suppression: int
    actionable_alerts: int
    incidents: int
    noise_reduction_pct: float
    actionable_alert_rate_pct: float
    correlation_effectiveness_pct: float
    duplicates_removed: int
    suppressed: int


def dedup(events: list[Event], window_min: int = SUPPRESSION_WINDOW_MIN) -> tuple[list[Event], int]:
    """Keep the first event per fingerprint in each window; count the rest."""
    kept: list[Event] = []
    last_seen: dict[str, int] = {}
    removed = 0
    for event in sorted(events, key=lambda e: (e.minute, e.event_id)):
        last = last_seen.get(event.fingerprint)
        if last is not None and event.minute - last < window_min:
            removed += 1
            continue
        last_seen[event.fingerprint] = event.minute
        kept.append(event)
    return kept, removed


def suppress(events: list[Event], suppressed_metrics: frozenset[str] | None = None) -> tuple[list[Event], int]:
    """Drop known-noise alert classes (flapping MINOR warnings)."""
    suppressed_metrics = suppressed_metrics or frozenset({"conn_pool_warn"})
    kept = [e for e in events if not (e.kind == "alert" and e.metric in suppressed_metrics)]
    return kept, len(events) - len(kept)


def correlate(events: list[Event], window_min: int = CORRELATION_WINDOW_MIN) -> list[Incident]:
    """Group alert events into incidents by root cause via the topology.

    An event is attributed to the earliest CRITICAL/MAJOR service in the
    same window whose blast radius contains the event's service; events
    with no such root become their own single-service incident.
    """
    alerts = sorted(
        [e for e in events if e.kind == "alert" and e.severity in ("CRITICAL", "MAJOR")],
        key=lambda e: (e.minute, e.event_id),
    )
    incidents: list[Incident] = []
    used: set[str] = set()
    from .events import SERVICES

    for event in alerts:
        if event.event_id in used:
            continue
        radius = blast_radius(event.service)
        group = [
            e for e in alerts
            if e.event_id not in used
            and e.minute - event.minute < window_min
            and e.minute >= event.minute
            and e.service in radius
        ]
        for e in group:
            used.add(e.event_id)
        services = sorted({e.service for e in group})
        severity = "CRITICAL" if any(e.severity == "CRITICAL" for e in group) else "MAJOR"
        incidents.append(Incident(
            incident_id=f"INC-{len(incidents) + 1:03d}",
            root_service=event.service,
            services=services,
            severity=severity,
            first_minute=min(e.minute for e in group),
            last_minute=max(e.minute for e in group),
            event_count=len(group),
            owner=SERVICES.get(event.service, {}).get("owner", "unknown"),
            summary=(f"{event.service} degraded; {len(group)} correlated alerts "
                     f"across {len(services)} services"),
        ))
    return incidents


def noise_report(raw_alerts: list[Event], deduped: list[Event],
                 suppressed: list[Event], incidents: list[Incident]) -> NoiseReport:
    """Measure Event Management effectiveness from the pipeline stages."""
    raw = len(raw_alerts)
    after_dedup = len(deduped)
    after_suppression = len(suppressed)
    actionable = sum(i.event_count for i in incidents)
    correlated = sum(1 for i in incidents if len(i.services) > 1)
    return NoiseReport(
        raw_alerts=raw,
        after_dedup=after_dedup,
        after_suppression=after_suppression,
        actionable_alerts=actionable,
        incidents=len(incidents),
        noise_reduction_pct=round(100.0 * (raw - after_suppression) / raw, 1) if raw else 0.0,
        actionable_alert_rate_pct=round(100.0 * actionable / after_suppression, 1) if after_suppression else 0.0,
        correlation_effectiveness_pct=round(100.0 * correlated / len(incidents), 1) if incidents else 0.0,
        duplicates_removed=raw - after_dedup,
        suppressed=after_dedup - after_suppression,
    )
