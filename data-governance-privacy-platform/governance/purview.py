"""Purview-style sensitivity labeling and DLP policy checks.

Models the core loop of a data-protection product such as Microsoft
Purview: discover sensitive information types (SITs) in documents,
auto-apply a sensitivity label from what was found, and enforce DLP
policy when labeled content is shared or exported.

Labels (least to most sensitive, Purview naming):
``Public`` < ``General`` < ``Confidential`` < ``Highly Confidential``.

Discovery reuses the detectors already in this platform: card numbers
with a Luhn check and SSNs with area validity (``dlp.py`` shapes),
credentials by known prefix, emails and phones. Every finding names
the SIT that fired, carries a confidence score, and keeps only masked
evidence — raw values are never stored in a scan result.

Auto-labeling policy:
- payment card, SSN, or credential found  -> Highly Confidential
- email / phone found                     -> Confidential
- internal-only marking, no SIT           -> General
- nothing found                           -> Public

A label can only move up automatically. Downgrading a label requires
a justification string and is recorded in the audit log, mirroring
Purview's downgrade-justification control.

DLP policy check (``check_share``): given a document's label and an
action (share-internal, share-external, export, print), returns
``allow`` / ``warn`` / ``block`` / ``audit`` with the rule that fired:
- Highly Confidential + external share or export -> block
- Confidential + external share                  -> warn (override
  allowed with justification, recorded)
- Confidential / Highly Confidential + print     -> audit
- everything else                                -> allow

All documents are synthetic and seeded by the caller (see
``run_purview.py``). Nothing contacts a real tenant or network.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

PUBLIC = "Public"
GENERAL = "General"
CONFIDENTIAL = "Confidential"
HIGHLY_CONFIDENTIAL = "Highly Confidential"

_LABEL_RANK = {PUBLIC: 0, GENERAL: 1, CONFIDENTIAL: 2, HIGHLY_CONFIDENTIAL: 3}

ALLOW = "allow"
WARN = "warn"
BLOCK = "block"
AUDIT = "audit"

_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_SSN_RE = re.compile(r"\b(\d{3})-(\d{2})-(\d{4})\b")
_SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{12,}|ghp_[A-Za-z0-9]{8,})\b")
_EMAIL_RE = re.compile(r"\b[^@\s]+@[^@\s]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"\b\+?1?[-.\s]?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b")
_INTERNAL_RE = re.compile(r"internal only|proprietary|do not distribute", re.I)


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mask(value: str, keep: int = 4) -> str:
    if len(value) <= keep:
        return "*" * len(value)
    return "*" * (len(value) - keep) + value[-keep:]


@dataclass(frozen=True)
class SitFinding:
    sit: str          # sensitive information type, e.g. "credit-card"
    label: str        # label this SIT implies
    confidence: float
    evidence: str     # masked, never raw


@dataclass
class Document:
    doc_id: str
    title: str
    body: str
    label: str = PUBLIC
    findings: List[SitFinding] = field(default_factory=list)


@dataclass(frozen=True)
class DlpDecision:
    action: str       # allow / warn / block / audit
    rule: str
    label: str
    operation: str


class LabelStore:
    """Documents, their labels, and an append-only audit log."""

    def __init__(self) -> None:
        self.documents: Dict[str, Document] = {}
        self.audit: List[Dict[str, str]] = []

    def add(self, doc_id: str, title: str, body: str) -> Document:
        doc = Document(doc_id=doc_id, title=title, body=body)
        self.documents[doc_id] = doc
        return doc

    # -- discovery + auto-labeling -------------------------------------
    def scan(self, doc_id: str) -> Document:
        """Discover SITs in a document and auto-apply the label.

        The label only ever moves up on scan; a lower scan result
        never silently downgrades an existing label.
        """
        doc = self.documents[doc_id]
        findings: List[SitFinding] = []
        for m in _CARD_RE.finditer(doc.body):
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19 and _luhn_ok(digits):
                findings.append(SitFinding("credit-card", HIGHLY_CONFIDENTIAL, 0.95, _mask(digits)))
        for m in _SSN_RE.finditer(doc.body):
            area = int(m.group(1))
            if area not in (0, 666) and area < 900:
                findings.append(SitFinding("ssn", HIGHLY_CONFIDENTIAL, 0.9, _mask(m.group(0))))
        for m in _SECRET_RE.finditer(doc.body):
            findings.append(SitFinding("credential", HIGHLY_CONFIDENTIAL, 0.95, _mask(m.group(0))))
        for m in _EMAIL_RE.finditer(doc.body):
            findings.append(SitFinding("email", CONFIDENTIAL, 0.85, _mask(m.group(0))))
        for m in _PHONE_RE.finditer(doc.body):
            findings.append(SitFinding("phone", CONFIDENTIAL, 0.8, _mask(m.group(0))))
        doc.findings = findings

        implied = PUBLIC
        for f in findings:
            if _LABEL_RANK[f.label] > _LABEL_RANK[implied]:
                implied = f.label
        if implied == PUBLIC and _INTERNAL_RE.search(doc.body):
            implied = GENERAL
        if _LABEL_RANK[implied] > _LABEL_RANK[doc.label]:
            self.audit.append({"doc": doc_id, "event": "auto-label",
                               "from": doc.label, "to": implied,
                               "sits": ",".join(sorted({f.sit for f in findings}))})
            doc.label = implied
        return doc

    def scan_all(self) -> List[Document]:
        return [self.scan(doc_id) for doc_id in sorted(self.documents)]

    # -- manual label changes ------------------------------------------
    def set_label(self, doc_id: str, label: str,
                  justification: Optional[str] = None) -> Document:
        if label not in _LABEL_RANK:
            raise ValueError(f"unknown label: {label}")
        doc = self.documents[doc_id]
        if _LABEL_RANK[label] < _LABEL_RANK[doc.label]:
            if not justification or not justification.strip():
                raise ValueError("downgrading a label requires a justification")
            self.audit.append({"doc": doc_id, "event": "downgrade",
                               "from": doc.label, "to": label,
                               "justification": justification.strip()})
        else:
            self.audit.append({"doc": doc_id, "event": "label",
                               "from": doc.label, "to": label})
        doc.label = label
        return doc

    # -- DLP policy -----------------------------------------------------
    def check_share(self, doc_id: str, operation: str,
                    justification: Optional[str] = None) -> DlpDecision:
        """DLP policy check for share/export/print of a labeled doc."""
        doc = self.documents[doc_id]
        label, op = doc.label, operation
        if label == HIGHLY_CONFIDENTIAL and op in ("share-external", "export"):
            decision = DlpDecision(BLOCK, "dlp:highly-confidential-egress", label, op)
        elif label == CONFIDENTIAL and op == "share-external":
            if justification and justification.strip():
                decision = DlpDecision(ALLOW, "dlp:confidential-external-override", label, op)
            else:
                decision = DlpDecision(WARN, "dlp:confidential-external-warn", label, op)
        elif label in (CONFIDENTIAL, HIGHLY_CONFIDENTIAL) and op == "print":
            decision = DlpDecision(AUDIT, "dlp:sensitive-print-audit", label, op)
        else:
            decision = DlpDecision(ALLOW, "dlp:default-allow", label, op)
        self.audit.append({"doc": doc_id, "event": "dlp-check",
                           "operation": op, "action": decision.action,
                           "rule": decision.rule})
        return decision

    def label_counts(self) -> Dict[str, int]:
        counts = {label: 0 for label in _LABEL_RANK}
        for doc in self.documents.values():
            counts[doc.label] += 1
        return counts
