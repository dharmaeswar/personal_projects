"""Sensitive-data detectors for the inline DLP inspection engine.

Each detector is a named pattern plus an optional validator. A finding
carries the detector name, the matched span, and a confidence score, so
every decision the engine makes names the detector that fired.

All example values in tests and the demo are synthetic. Nothing here
touches real customer data, real card numbers, or real credentials.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Finding:
    """One sensitive-data hit inside a scanned body."""

    detector: str
    kind: str
    start: int
    end: int
    confidence: float
    masked_value: str

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


def _mask(value: str, keep: int = 4) -> str:
    """Keep the last `keep` characters, mask the rest (never log raw hits)."""
    if len(value) <= keep:
        return "*" * len(value)
    return "*" * (len(value) - keep) + value[-keep:]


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


def _iban_ok(value: str) -> bool:
    compact = re.sub(r"\s+", "", value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact):
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(int(c, 36)) if c.isalpha() else c for c in rearranged)
    return int(numeric) % 97 == 1


# (detector, kind, regex, base confidence, validator or None)
_PATTERNS: list[tuple[str, str, str, float, object]] = [
    ("credit_card", "payment_card",
     r"\b(?:\d[ -]?){13,19}\b", 0.95, _luhn_ok),
    ("ssn", "us_ssn",
     r"\b\d{3}-\d{2}-\d{4}\b", 0.90, None),
    ("iban", "bank_account",
     r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b",
     0.90, _iban_ok),
    ("api_key", "secret",
     r"\b(?:sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|"
     r"xox[baprs]-[A-Za-z0-9-]{10,})\b", 0.92, None),
    ("api_key_assignment", "secret",
     r"(?i)\b(?:api[_-]?key|client[_-]?secret|access[_-]?token)\b\s*[:=]\s*"
     r"['\"]?([A-Za-z0-9_\-./]{16,})['\"]?", 0.88, None),
    ("mrn", "health_record",
     r"(?i)\bMRN\s*[:#-]?\s*(\d{6,10})\b", 0.85, None),
    ("email", "personal",
     r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", 0.60, None),
    ("us_phone", "personal",
     r"\b(?:\+1[-. ]?)?(?:\(?\d{3}\)?[-. ])\d{3}[-. ]\d{4}\b", 0.55, None),
    ("us_passport", "personal",
     r"\b[CE][0-9]{8}\b", 0.60, None),
]

_COMPILED: list[tuple[str, str, "re.Pattern[str]", float, object]] = [
    (name, kind, re.compile(pat), conf, val)
    for name, kind, pat, conf, val in _PATTERNS
]

# SSN area numbers that can never be real: 000, 666, 900-999.
_SSN_BAD_AREA = re.compile(r"^(000|666|9\d\d)-")


def find_all(text: str) -> list[Finding]:
    """Scan `text` and return every sensitive-data finding, in order."""
    findings: list[Finding] = []
    for name, kind, pattern, confidence, validator in _COMPILED:
        for match in pattern.finditer(text):
            value = match.group(0)
            if name == "credit_card":
                digits = re.sub(r"\D", "", value)
                if not 13 <= len(digits) <= 19:
                    continue
                if validator is not None and not validator(digits):
                    findings.append(Finding(
                        name, kind, match.start(), match.end(), 0.35,
                        _mask(value)))
                    continue
            if name == "ssn" and _SSN_BAD_AREA.match(value):
                continue
            if name == "iban" and validator is not None and not validator(value):
                continue
            if name == "api_key_assignment":
                # Mask the secret part only; the key name is not sensitive.
                secret = match.group(1)
                findings.append(Finding(
                    name, kind, match.start(1), match.end(1), confidence,
                    _mask(secret)))
                continue
            findings.append(Finding(
                name, kind, match.start(), match.end(), confidence,
                _mask(value)))
    findings.sort(key=lambda f: (f.start, f.end))
    return _dedupe(findings)


def _dedupe(findings: list[Finding]) -> list[Finding]:
    """Drop a finding fully inside a higher-confidence finding."""
    kept: list[Finding] = []
    for cand in sorted(findings, key=lambda f: (-f.confidence, f.start)):
        if any(k.start <= cand.start and cand.end <= k.end for k in kept):
            continue
        kept.append(cand)
    kept.sort(key=lambda f: (f.start, f.end))
    return kept


def shannon_entropy(text: str) -> float:
    """Shannon entropy in bits per character; high values hint at secrets."""
    if not text:
        return 0.0
    counts: dict[str, int] = {}
    for ch in text:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(text)
    return -sum((c / total) * math.log2(c / total) for c in counts.values())
