"""Inline data loss prevention (DLP) inspection.

This module models the in-line side of data protection: payloads are
scanned *as they flow* (an HTTP request or response body, a file upload,
an API call) instead of after they land in a table. That is the part of
the platform the column classifier in ``classify.py`` does not cover —
it classifies data at rest; this module detects, scores and acts on
sensitive data in motion.

Detection combines three signals, the way a real DLP engine does:

1. Pattern detectors — card numbers (with a Luhn check), SSNs, API keys
   and secrets, health-record identifiers.
2. A statistical signal — Shannon entropy of long tokens, which catches
   high-entropy secrets that match no known prefix.
3. Keyword context — "trade secret", "proprietary", "internal only" and
   similar markings, which raise the confidence of a nearby pattern hit
   and can flag a document on their own at low confidence.

Every finding names the detector that fired and carries a confidence
score, so a policy decision is explainable. A policy then maps findings
to an action: ``allow``, ``redact`` (let the traffic through with the
sensitive spans replaced), ``block`` or ``quarantine`` (hold for review).

All traffic here is synthetic and seeded by the caller (see
``run_dlp.py``). Nothing contacts a real network, proxy, or customer.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# Sensitivity levels, shared with classify.py.
PUBLIC = "public"
INTERNAL = "internal"
CONFIDENTIAL = "confidential"
RESTRICTED = "restricted"

# Policy actions.
ALLOW = "allow"
REDACT = "redact"
BLOCK = "block"
QUARANTINE = "quarantine"

# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Finding:
    """One detected piece of sensitive data inside a payload."""

    detector: str  # e.g. "card-number", "ssn", "secret", "health-record"
    category: str  # e.g. "payment-card", "health-record", "credential"
    sensitivity: str
    confidence: float  # 0.0 - 1.0
    evidence: str  # masked excerpt, never the raw value
    start: int
    end: int

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")


def mask_evidence(value: str, keep: int = 4) -> str:
    """Mask a matched value, keeping only the last ``keep`` characters."""
    if len(value) <= keep:
        return "*" * len(value)
    if keep <= 0:
        return "*" * len(value)
    return "*" * (len(value) - keep) + value[-keep:]


# ---------------------------------------------------------------------------
# Statistical signal: Shannon entropy
# ---------------------------------------------------------------------------


def shannon_entropy(text: str) -> float:
    """Shannon entropy of ``text`` in bits per character (0 for empty)."""
    if not text:
        return 0.0
    counts: Dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(text)
    entropy = 0.0
    for count in counts.values():
        p = count / total
        entropy -= p * math.log2(p)
    return entropy


# ---------------------------------------------------------------------------
# Pattern detectors
# ---------------------------------------------------------------------------

# A run of 13-19 digits, optionally grouped with spaces or dashes.
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?1?[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")
# Health-record identifiers: MRN / patient id / record number shapes.
_MRN_RE = re.compile(r"\b(?:MRN|PATIENT[ -]?ID|RECORD[ -]?NO)[\s:#]*([A-Za-z0-9-]{6,12})\b", re.I)
# Known secret prefixes.
_SECRET_PREFIX_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|"
    r"xox[baprs]-[A-Za-z0-9-]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)\b"
)
# Long bare tokens, candidates for the entropy check.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-+/=]{20,}")

# Keyword context that marks a document as sensitive on its own.
_TRADE_SECRET_RE = re.compile(
    r"\b(trade secret|proprietary|internal only|do not (share|distribute)|"
    r"confidential|attorney[- ]client privileged)\b",
    re.I,
)
_HEALTH_KEYWORD_RE = re.compile(
    r"\b(diagnosis|prescription|patient|medical record|lab result|"
    r"health insurance|treatment plan)\b",
    re.I,
)

# Entropy above this for a long token counts as a likely secret.
SECRET_ENTROPY_THRESHOLD = 4.2
# A token this long with entropy above the threshold is a secret finding.
SECRET_TOKEN_MIN_LEN = 20


def luhn_valid(number: str) -> bool:
    """Luhn checksum check for a card number (digits only)."""
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    if len(digits) < 13 or len(digits) > 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _ssn_valid(value: str) -> bool:
    """SSN shape check: area 000, 666, 900-999 are never issued."""
    area = int(value[:3])
    group = int(value[4:6])
    serial = int(value[7:11])
    if area in (0, 666) or area >= 900:
        return False
    if group == 0 or serial == 0:
        return False
    return True


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def _dedupe(findings: List[Finding]) -> List[Finding]:
    """Drop overlapping findings, keeping the highest-confidence one."""
    kept: List[Finding] = []
    for finding in sorted(findings, key=lambda f: (-f.confidence, f.start)):
        if any(_overlaps(finding.start, finding.end, k.start, k.end) for k in kept):
            continue
        kept.append(finding)
    return sorted(kept, key=lambda f: f.start)


def classify_text(payload: str) -> List[Finding]:
    """Scan ``payload`` and return every sensitive-data finding in it.

    Findings are ordered by position. Overlapping matches are resolved
    in favour of the highest-confidence detector.
    """
    if not payload:
        return []
    findings: List[Finding] = []

    for match in _CARD_RE.finditer(payload):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 13 or len(digits) > 19:
            continue
        if luhn_valid(raw):
            confidence = 0.95
        else:
            confidence = 0.55  # card-shaped, but fails the checksum
        findings.append(Finding(
            detector="card-number",
            category="payment-card",
            sensitivity=RESTRICTED,
            confidence=confidence,
            evidence=mask_evidence(digits),
            start=match.start(),
            end=match.end(),
        ))

    for match in _SSN_RE.finditer(payload):
        raw = match.group(0)
        confidence = 0.90 if _ssn_valid(raw) else 0.60
        findings.append(Finding(
            detector="ssn",
            category="government-id",
            sensitivity=RESTRICTED,
            confidence=confidence,
            evidence=mask_evidence(raw, keep=4),
            start=match.start(),
            end=match.end(),
        ))

    for match in _SECRET_PREFIX_RE.finditer(payload):
        findings.append(Finding(
            detector="secret-prefix",
            category="credential",
            sensitivity=RESTRICTED,
            confidence=0.95,
            evidence=mask_evidence(match.group(0)),
            start=match.start(),
            end=match.end(),
        ))

    # High-entropy long tokens with no known prefix: likely secrets.
    for match in _TOKEN_RE.finditer(payload):
        token = match.group(0)
        if len(token) < SECRET_TOKEN_MIN_LEN:
            continue
        if any(_overlaps(match.start(), match.end(), f.start, f.end) for f in findings):
            continue
        if shannon_entropy(token) >= SECRET_ENTROPY_THRESHOLD:
            findings.append(Finding(
                detector="secret-entropy",
                category="credential",
                sensitivity=RESTRICTED,
                confidence=0.75,
                evidence=mask_evidence(token),
                start=match.start(),
                end=match.end(),
            ))

    for match in _MRN_RE.finditer(payload):
        findings.append(Finding(
            detector="health-record-id",
            category="health-record",
            sensitivity=RESTRICTED,
            confidence=0.85,
            evidence=mask_evidence(match.group(1)),
            start=match.start(),
            end=match.end(),
        ))

    # Health keywords next to a health-record id raise the record's
    # confidence; on their own they are only a low-confidence flag.
    health_hits = list(_HEALTH_KEYWORD_RE.finditer(payload))
    if health_hits and not any(f.category == "health-record" for f in findings):
        first = health_hits[0]
        findings.append(Finding(
            detector="health-keyword",
            category="health-record",
            sensitivity=CONFIDENTIAL,
            confidence=0.45,
            evidence=first.group(0).lower(),
            start=first.start(),
            end=first.end(),
        ))

    for match in _TRADE_SECRET_RE.finditer(payload):
        findings.append(Finding(
            detector="trade-secret-keyword",
            category="trade-secret",
            sensitivity=CONFIDENTIAL,
            confidence=0.60,
            evidence=match.group(0).lower(),
            start=match.start(),
            end=match.end(),
        ))

    for match in _EMAIL_RE.finditer(payload):
        findings.append(Finding(
            detector="email",
            category="contact",
            sensitivity=CONFIDENTIAL,
            confidence=0.80,
            evidence=mask_evidence(match.group(0), keep=0),
            start=match.start(),
            end=match.end(),
        ))

    return _dedupe(findings)


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def score_payload(payload: str) -> Tuple[float, str]:
    """Score a payload 0.0-1.0 and label it (clean / low / medium / high).

    The score is the highest finding confidence, boosted when several
    independent detectors fire on the same payload. A payload with no
    findings scores 0.0 and is labelled "clean".
    """
    findings = classify_text(payload)
    if not findings:
        return 0.0, "clean"
    score = max(f.confidence for f in findings)
    if len(findings) >= 3:
        score = min(1.0, score + 0.05)
    if len(findings) >= 5:
        score = min(1.0, score + 0.05)
    if score >= 0.85:
        label = "high"
    elif score >= 0.60:
        label = "medium"
    else:
        label = "low"
    return round(score, 2), label


# ---------------------------------------------------------------------------
# Policy and enforcement
# ---------------------------------------------------------------------------


@dataclass
class Policy:
    """Maps finding categories to an enforcement action.

    ``category_actions`` names the action per category; anything not
    named falls back to ``default_action``. ``block_threshold`` is the
    minimum confidence at which a BLOCK-category finding actually
    blocks (a low-confidence hit is redacted instead, so a weak signal
    never drops traffic on its own).
    """

    name: str = "default-dlp-policy"
    category_actions: Dict[str, str] = field(default_factory=lambda: {
        "payment-card": BLOCK,
        "government-id": BLOCK,
        "credential": BLOCK,
        "health-record": REDACT,
        "trade-secret": QUARANTINE,
        "contact": REDACT,
    })
    default_action: str = ALLOW
    block_threshold: float = 0.70


DEFAULT_POLICY = Policy()


def redact_text(payload: str, findings: Sequence[Finding]) -> str:
    """Replace each finding's span with ``[REDACTED:<category>]``."""
    if not findings:
        return payload
    out: List[str] = []
    cursor = 0
    for finding in sorted(findings, key=lambda f: f.start):
        out.append(payload[cursor:finding.start])
        out.append("[REDACTED:%s]" % finding.category)
        cursor = finding.end
    out.append(payload[cursor:])
    return "".join(out)


@dataclass
class Verdict:
    """The policy decision for one inspected payload."""

    action: str
    findings: List[Finding]
    score: float
    label: str
    redacted_text: Optional[str] = None
    reason: str = ""
    bytes_scanned: int = 0
    scan_ms: float = 0.0


def apply_policy(payload: str, policy: Optional[Policy] = None) -> Verdict:
    """Inspect ``payload`` and return the policy verdict for it."""
    policy = policy or DEFAULT_POLICY
    started = time.perf_counter()
    findings = classify_text(payload)
    score, label = score_payload(payload)
    scan_ms = (time.perf_counter() - started) * 1000.0

    if not findings:
        return Verdict(
            action=ALLOW, findings=[], score=0.0, label="clean",
            reason="no sensitive data detected",
            bytes_scanned=len(payload.encode("utf-8")), scan_ms=scan_ms,
        )

    # The strongest action wins: block > quarantine > redact > allow.
    rank = {ALLOW: 0, REDACT: 1, QUARANTINE: 2, BLOCK: 3}
    action = ALLOW
    reasons: List[str] = []
    for finding in findings:
        wanted = policy.category_actions.get(finding.category, policy.default_action)
        if wanted == BLOCK and finding.confidence < policy.block_threshold:
            wanted = REDACT  # weak signal: redact, do not block
        if rank[wanted] > rank[action]:
            action = wanted
        reasons.append("%s (%s, %.2f)" % (finding.detector, finding.category, finding.confidence))

    redacted = redact_text(payload, findings) if action in (REDACT, QUARANTINE, BLOCK) else None
    return Verdict(
        action=action,
        findings=findings,
        score=score,
        label=label,
        redacted_text=redacted,
        reason="; ".join(reasons),
        bytes_scanned=len(payload.encode("utf-8")),
        scan_ms=scan_ms,
    )


# ---------------------------------------------------------------------------
# Traffic inspection
# ---------------------------------------------------------------------------


@dataclass
class TrafficRequest:
    """One synthetic in-line request to inspect."""

    request_id: str
    method: str
    path: str
    body: str = ""
    direction: str = "egress"  # egress (upload) or ingress (download)


@dataclass
class TrafficSummary:
    """Aggregate metrics for a batch of inspected requests."""

    requests: int
    bytes_scanned: int
    findings: int
    by_category: Dict[str, int]
    by_action: Dict[str, int]
    avg_scan_ms: float
    max_scan_ms: float
    blocked: int
    redacted: int
    quarantined: int


def inspect_request(request: TrafficRequest,
                    policy: Optional[Policy] = None) -> Verdict:
    """Inspect one request body and return its policy verdict."""
    return apply_policy(request.body, policy)


def inspect_traffic(requests: Sequence[TrafficRequest],
                    policy: Optional[Policy] = None) -> Tuple[List[Verdict], TrafficSummary]:
    """Inspect a batch of requests and summarise the run.

    Returns the per-request verdicts (same order as ``requests``) and an
    aggregate summary with counts, per-category and per-action totals,
    and scan-latency statistics — the observability a DLP service needs
    to prove it keeps up with line rate.
    """
    policy = policy or DEFAULT_POLICY
    verdicts = [inspect_request(req, policy) for req in requests]
    by_category: Dict[str, int] = {}
    by_action: Dict[str, int] = {}
    total_ms = 0.0
    max_ms = 0.0
    total_bytes = 0
    total_findings = 0
    for verdict in verdicts:
        total_bytes += verdict.bytes_scanned
        total_findings += len(verdict.findings)
        total_ms += verdict.scan_ms
        max_ms = max(max_ms, verdict.scan_ms)
        by_action[verdict.action] = by_action.get(verdict.action, 0) + 1
        for finding in verdict.findings:
            by_category[finding.category] = by_category.get(finding.category, 0) + 1
    summary = TrafficSummary(
        requests=len(requests),
        bytes_scanned=total_bytes,
        findings=total_findings,
        by_category=dict(sorted(by_category.items())),
        by_action=dict(sorted(by_action.items())),
        avg_scan_ms=round(total_ms / len(verdicts), 3) if verdicts else 0.0,
        max_scan_ms=round(max_ms, 3),
        blocked=by_action.get(BLOCK, 0),
        redacted=by_action.get(REDACT, 0),
        quarantined=by_action.get(QUARANTINE, 0),
    )
    return verdicts, summary
