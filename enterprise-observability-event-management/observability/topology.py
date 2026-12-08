"""Service topology (CMDB-style) and enrichment.

Models the configuration-item graph an Event Management integration
would read from a CMDB: each service has an owner team, a tier, and a
list of services it depends on. Correlation and impact determination
walk this graph instead of guessing from event text.
"""
from __future__ import annotations

from .events import SERVICES

# service -> services it calls. Mirrors the seeded generator's incidents:
# checkout-api depends on payments-api, so a payments-api outage shows
# up as checkout-api errors too.
DEPENDENCIES: dict[str, list[str]] = {
    "gateway": ["auth-service", "checkout-api", "search-api"],
    "auth-service": ["inventory-db"],
    "checkout-api": ["payments-api", "inventory-db"],
    "payments-api": ["inventory-db"],
    "search-api": ["inventory-db"],
    "inventory-db": [],
}


def dependents(service: str) -> list[str]:
    """Services that (transitively) depend on the given service."""
    out: list[str] = []
    for candidate, deps in DEPENDENCIES.items():
        if service in deps and candidate not in out:
            out.append(candidate)
    # One transitive hop is enough for this six-service graph.
    for direct in list(out):
        for candidate, deps in DEPENDENCIES.items():
            if direct in deps and candidate not in out:
                out.append(candidate)
    return sorted(out)


def blast_radius(service: str) -> list[str]:
    """The service itself plus everything that depends on it."""
    return sorted({service, *dependents(service)})


def enrich(event) -> dict:
    """Attach CMDB context (owner, tier, dependencies) to an event."""
    cfg = SERVICES.get(event.service, {})
    return {
        "event_id": event.event_id,
        "minute": event.minute,
        "service": event.service,
        "kind": event.kind,
        "metric": event.metric,
        "value": event.value,
        "severity": event.severity,
        "message": event.message,
        "fingerprint": event.fingerprint,
        "owner": cfg.get("owner", "unknown"),
        "tier": cfg.get("tier"),
        "depends_on": DEPENDENCIES.get(event.service, []),
        "dependents": dependents(event.service),
    }
