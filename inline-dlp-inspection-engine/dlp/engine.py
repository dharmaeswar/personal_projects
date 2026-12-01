"""Inline inspection pipeline: scan -> classify -> enforce, per request.

The engine scans a request or response body in bounded chunks (streaming,
so a large upload never needs the whole body in memory twice), classifies
the document, applies the ordered policy, and records metrics and a
structured audit log. Oversize bodies and scan errors follow the
configured failure mode: fail-open (allow + log) or fail-closed (block).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .classifier import Classification, classify, classify_with_findings
from .detectors import Finding, find_all
from .metrics import Metrics
from .observability import AuditLog
from .policy import Decision, Policy, redact_body
from .resilience import CircuitBreaker

DEFAULT_MAX_BODY_BYTES = 5 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
OVERLAP = 256


@dataclass
class InspectionRequest:
    request_id: str
    direction: str  # "upload" or "download"
    method: str
    path: str
    body: str
    content_type: str = "text/plain"


@dataclass
class InspectionResult:
    request_id: str
    action: str
    rule_name: str
    label: str
    score: float
    findings_count: int
    redacted_body: str | None
    latency_ms: float
    audit_id: str


@dataclass
class Engine:
    policy: Policy = field(default_factory=Policy)
    metrics: Metrics = field(default_factory=Metrics)
    audit: AuditLog = field(default_factory=AuditLog)
    fail_mode: str = "fail-open"  # or "fail-closed"
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    classifier_breaker: CircuitBreaker = field(
        default_factory=lambda: CircuitBreaker("classifier"))

    def __post_init__(self) -> None:
        if self.fail_mode not in ("fail-open", "fail-closed"):
            raise ValueError("fail_mode must be fail-open or fail-closed")

    def _scan_chunks(self, body: str) -> Classification:
        """Scan in overlapping chunks; findings merge across boundaries.

        Chunks overlap by 256 chars so a pattern split across a boundary
        is still found; the detector dedupe drops double-counted hits.
        Keyword and feature scoring still run over the full text.
        """
        if len(body) <= CHUNK_SIZE:
            return classify(body)
        findings: list = []
        step = CHUNK_SIZE - OVERLAP
        for start in range(0, len(body), step):
            chunk = body[start:start + CHUNK_SIZE]
            chunk_findings = find_all(chunk)
            for f in chunk_findings:
                findings.append(Finding(
                    f.detector, f.kind, f.start + start, f.end + start,
                    f.confidence, f.masked_value))
            if start + CHUNK_SIZE >= len(body):
                break
        return classify_with_findings(body, findings)

    def inspect(self, request: InspectionRequest) -> InspectionResult:
        started = time.perf_counter()
        if len(request.body.encode("utf-8", "ignore")) > self.max_body_bytes:
            return self._failure(
                request, started,
                reason=f"body exceeds {self.max_body_bytes} bytes")
        try:
            result = self.classifier_breaker.call(
                lambda: self._scan_chunks(request.body))
        except Exception as exc:  # noqa: BLE001 - failure mode decides
            return self._failure(request, started, reason=f"scan error: {exc}")
        decision = self._enforce(request, result)
        latency_ms = (time.perf_counter() - started) * 1000
        return self._record(request, result, decision, latency_ms)

    def _enforce(self, request: InspectionRequest,
                 result: Classification) -> Decision:
        kinds = {f.kind for f in result.findings}
        decision = self.policy.evaluate(
            label=result.label, direction=request.direction,
            kinds=kinds, path=request.path)
        if decision.action == "REDACT":
            decision.redacted_body = redact_body(request.body, result.findings)
        return decision

    def _record(self, request: InspectionRequest, result: Classification,
                decision: Decision, latency_ms: float) -> InspectionResult:
        self.metrics.record(request.direction, decision.action,
                            len(result.findings), latency_ms)
        audit_id = self.audit.log(
            "inspect", request_id=request.request_id,
            direction=request.direction, path=request.path,
            label=result.label, score=result.score,
            action=decision.action, rule=decision.rule_name,
            findings=len(result.findings))
        return InspectionResult(
            request_id=request.request_id, action=decision.action,
            rule_name=decision.rule_name, label=result.label,
            score=result.score, findings_count=len(result.findings),
            redacted_body=decision.redacted_body,
            latency_ms=round(latency_ms, 2), audit_id=audit_id)

    def _failure(self, request: InspectionRequest, started: float,
                 reason: str) -> InspectionResult:
        latency_ms = (time.perf_counter() - started) * 1000
        if self.fail_mode == "fail-closed":
            action, rule = "BLOCK", "fail-closed"
        else:
            action, rule = "ALLOW", "fail-open"
        self.metrics.record(request.direction, action, 0, latency_ms)
        audit_id = self.audit.log(
            "inspect-failed", request_id=request.request_id,
            direction=request.direction, path=request.path,
            action=action, rule=rule, reason=reason)
        return InspectionResult(
            request_id=request.request_id, action=action, rule_name=rule,
            label="unknown", score=0.0, findings_count=0,
            redacted_body=None, latency_ms=round(latency_ms, 2),
            audit_id=audit_id)
