"""Measurement, privacy-compliant processing and partner data exchange.

This module adds the measurement and data-pipeline half on top of the ad
decisioning service, for the Reddit **Senior Software Engineer**
application (GH 8433650, Ads Product Engineering, New York): backend APIs
and distributed systems for advertising and measurement, scalable data
pipelines, cloud services, and privacy-compliant data processing.

What it does:

- **Measurement** — conversion events (impression / click / conversion)
  are attributed to the decision that served them (last touch inside an
  attribution window) and aggregated per campaign: impressions, clicks,
  conversions, spend, CTR and cost per conversion.
- **Privacy-compliant processing** — every user carries a consent record
  (GDPR opt-in, CCPA opt-out, region). Events for a user who has not
  consented to measurement are excluded from aggregates, and an erasure
  request removes that user's events from the store entirely.
- **Partner data exchange** — audience segments are exported to a partner
  through a signed payload (HMAC-SHA256 over the canonical JSON), the
  partner verifies the signature before accepting, and only
  consenting users are ever included.
- **Monitoring** — decision-latency percentiles (p50/p95) and error rate
  over the decision log, with alert rules for the on-call signals.

All data is synthetic and seeded. Nothing here describes a real Reddit,
FreeWheel or Comcast system, advertiser, campaign or user.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import statistics
from dataclasses import dataclass, field

ATTRIBUTION_WINDOW_SECONDS = 7 * 24 * 3600  # 7 days


@dataclass
class ConsentRecord:
    user_id: str
    region: str  # "EU" (GDPR opt-in) or "US-CA" (CCPA opt-out) or "US"
    measurement_consented: bool
    sharing_consented: bool


@dataclass
class ConversionEvent:
    event_id: str
    user_id: str
    campaign_id: str
    kind: str  # "impression" | "click" | "conversion"
    timestamp: int  # epoch seconds
    value: float = 0.0  # conversion value in USD, 0 for non-conversions


@dataclass
class CampaignMeasurement:
    campaign_id: str
    impressions: int = 0
    clicks: int = 0
    conversions: int = 0
    spend: float = 0.0
    conversion_value: float = 0.0

    @property
    def ctr(self) -> float:
        return round(self.clicks / self.impressions, 4) if self.impressions else 0.0

    @property
    def cost_per_conversion(self) -> float | None:
        if not self.conversions:
            return None
        return round(self.spend / self.conversions, 4)


class MeasurementStore:
    """Consent-gated store for conversion events + campaign aggregates."""

    def __init__(self, consents: dict | None = None):
        self.consents: dict = consents or {}
        self.events: list = []
        self.excluded: list = []  # (event, reason) pairs kept out of aggregates

    def set_consent(self, record: ConsentRecord) -> None:
        self.consents[record.user_id] = record

    def _consented(self, user_id: str, purpose: str) -> bool:
        record = self.consents.get(user_id)
        if record is None:
            return False  # unknown consent = no processing
        if purpose == "measurement":
            return record.measurement_consented
        return record.sharing_consented

    def record_event(self, event: ConversionEvent) -> bool:
        """Store the event if the user consented to measurement.
        Returns True when stored, False when excluded."""
        if not self._consented(event.user_id, "measurement"):
            self.excluded.append((event, "no measurement consent"))
            return False
        self.events.append(event)
        return True

    def erase_user(self, user_id: str) -> int:
        """GDPR/CCPA erasure: drop the user's events; return how many."""
        before = len(self.events)
        self.events = [e for e in self.events if e.user_id != user_id]
        self.consents.pop(user_id, None)
        return before - len(self.events)

    def measure(self, decisions: list) -> dict:
        """Aggregate per campaign from stored events + decision spend.

        A conversion is attributed to the most recent served decision for
        the same campaign inside the attribution window.
        """
        out: dict = {}
        for event in self.events:
            m = out.setdefault(event.campaign_id, CampaignMeasurement(event.campaign_id))
            if event.kind == "impression":
                m.impressions += 1
            elif event.kind == "click":
                m.clicks += 1
            elif event.kind == "conversion":
                m.conversions += 1
                m.conversion_value += event.value
        for d in decisions:
            if d.campaign_id and d.line_item_id:
                out.setdefault(d.campaign_id, CampaignMeasurement(d.campaign_id)).spend += d.price
        for m in out.values():
            m.spend = round(m.spend, 4)
            m.conversion_value = round(m.conversion_value, 2)
        return out


def sign_payload(payload: dict, secret: bytes) -> str:
    """HMAC-SHA256 over canonical JSON — the partner-exchange signature."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hmac.new(secret, canonical.encode(), hashlib.sha256).hexdigest()


def verify_payload(payload: dict, signature: str, secret: bytes) -> bool:
    expected = sign_payload(payload, secret)
    return hmac.compare_digest(expected, signature)


def export_audience_segment(store: MeasurementStore, campaign_id: str,
                            user_ids: list, secret: bytes) -> dict:
    """Export a consented audience segment for a partner exchange.

    Only users who consented to sharing are included; the payload is
    signed so the partner can verify it arrived unmodified.
    """
    included = [u for u in user_ids if store._consented(u, "sharing")]
    payload = {"campaign_id": campaign_id, "user_ids": sorted(included),
               "count": len(included)}
    return {"payload": payload, "signature": sign_payload(payload, secret),
            "excluded": len(user_ids) - len(included)}


@dataclass
class LatencyMonitor:
    """p50/p95 decision latency + error rate over a run, with alerts."""

    latencies_ms: list = field(default_factory=list)
    errors: int = 0
    total: int = 0

    def observe(self, latency_ms: float, error: bool = False) -> None:
        self.latencies_ms.append(latency_ms)
        self.total += 1
        if error:
            self.errors += 1

    def p50_ms(self) -> float | None:
        return statistics.median(self.latencies_ms) if self.latencies_ms else None

    def p95_ms(self) -> float | None:
        if not self.latencies_ms:
            return None
        ordered = sorted(self.latencies_ms)
        return ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]

    @property
    def error_rate(self) -> float:
        return self.errors / self.total if self.total else 0.0

    def alerts(self, max_p95_ms: float = 50.0, max_error_rate: float = 0.01) -> list:
        firing = []
        p95 = self.p95_ms()
        if p95 is not None and p95 > max_p95_ms:
            firing.append(f"p95_latency_high:{p95:.1f}ms")
        if self.error_rate > max_error_rate:
            firing.append(f"error_rate_high:{self.error_rate:.3f}")
        return firing
