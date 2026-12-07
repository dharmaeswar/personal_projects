"""Event-driven screening pipeline: order -> retrieve -> normalize ->
validate -> report.

Events are processed in order through a small in-process queue, mirroring
an async/event-driven service. Provider fetches retry transient failures
with bounded attempts; a provider that stays down is recorded as an
incident with a root cause instead of failing the whole order silently.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date

from .normalize import normalize
from .providers import Provider, ProviderError, ProviderUnavailable
from .store import Store
from .validate import quarantine, validate

MAX_PROVIDER_ATTEMPTS = 3

ORDER_PLACED = "ORDER_PLACED"
RECORDS_RETRIEVED = "RECORDS_RETRIEVED"
NORMALIZED = "NORMALIZED"
VALIDATED = "VALIDATED"
REPORT_READY = "REPORT_READY"


@dataclass
class Event:
    kind: str
    order_id: str
    payload: object = None


@dataclass
class OrderResult:
    order_id: str
    license_number: str
    records: list[dict]
    quarantined: list[dict]
    incidents: list[dict]
    events: list[str]


class ScreeningPipeline:
    def __init__(self, providers: dict[str, Provider], store: Store | None = None,
                 today: date | None = None):
        self.providers = providers
        self.store = store or Store()
        self.today = today or date.today()

    def fetch_with_retry(self, provider: Provider, license_number: str,
                         order_id: str) -> list:
        """Bounded retries on transient failures; logs an incident if it stays down."""
        last_error: Exception | None = None
        for attempt in range(1, MAX_PROVIDER_ATTEMPTS + 1):
            try:
                return provider.fetch(license_number)
            except ProviderError as exc:
                last_error = exc
        # All attempts failed: record the incident with its root cause.
        self.store.log_incident(
            order_id,
            f"{provider.name} failed after {MAX_PROVIDER_ATTEMPTS} attempts",
            f"transient provider errors persisted: {last_error}",
        )
        return []

    def run_order(self, order_id: str, license_number: str,
                  driver_name: str) -> OrderResult:
        self.store.create_order(order_id, license_number, driver_name)
        queue: deque[Event] = deque([Event(ORDER_PLACED, order_id)])
        seen_events: list[str] = []
        raw_records: list = []
        canonical: list = []
        while queue:
            event = queue.popleft()
            seen_events.append(event.kind)
            if event.kind == ORDER_PLACED:
                for provider in self.providers.values():
                    try:
                        raw_records.extend(
                            self.fetch_with_retry(provider, license_number, order_id)
                        )
                    except ProviderUnavailable as exc:
                        self.store.log_incident(
                            order_id,
                            f"{provider.name} unavailable for this order",
                            str(exc),
                        )
                queue.append(Event(RECORDS_RETRIEVED, order_id))
            elif event.kind == RECORDS_RETRIEVED:
                canonical = [normalize(r) for r in raw_records]
                queue.append(Event(NORMALIZED, order_id))
            elif event.kind == NORMALIZED:
                for rec in canonical:
                    problems = validate(rec, today=self.today)
                    if problems:
                        self.store.save_quarantine(
                            order_id, quarantine(rec, problems))
                    else:
                        self.store.save_record(order_id, rec)
                queue.append(Event(VALIDATED, order_id))
            elif event.kind == VALIDATED:
                queue.append(Event(REPORT_READY, order_id))
            elif event.kind == REPORT_READY:
                self.store.set_order_status(order_id, "COMPLETE")
        return OrderResult(
            order_id=order_id,
            license_number=license_number,
            records=self.store.records_for(order_id),
            quarantined=self.store.quarantine_for(order_id),
            incidents=self.store.incidents_for(order_id),
            events=seen_events,
        )
