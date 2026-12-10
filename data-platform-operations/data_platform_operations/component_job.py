"""Associate-level component data job: extract, compile, transform.

Added Dec 10, 2026 for the Visa Associate Data Engineer role
(REF089618W, Foster City CA). The posting's shape: execute a component
design from senior engineers, create queries to extract and compile raw
data, apply basic modification techniques to transform it, merge data
into distributed systems, review and escalate pipeline alerts, fix basic
problems and escalate complex ones, and respect data-ecosystem
security, privacy and retention needs -- plus using tools to
investigate vulnerabilities in software code.

All data is synthetic. No Visa system, network or data is touched.
Standard library only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

_PAN_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_SECRET_PATTERNS = {
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private_key_block": re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    "hardcoded_password": re.compile(r"(?i)\bpassword\s*=\s*['\"][^'\"]+['\"]"),
    "bearer_token": re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{20,}"),
}

# Alert kinds an associate can fix from runbook guidance vs. kinds that
# must be escalated to senior engineers.
_BASIC_FIXABLE = {"stale_extract", "duplicate_batch", "null_spike", "late_arrival"}
_ESCALATE_ALWAYS = {"security_incident", "schema_breaking_change", "data_loss"}


@dataclass
class JobResult:
    partitions: dict[str, list[dict]] = field(default_factory=dict)
    quarantined: list[dict] = field(default_factory=list)
    expired_dropped: int = 0
    duplicates_removed: int = 0

    @property
    def row_count(self) -> int:
        return sum(len(rows) for rows in self.partitions.values())

    def control_total(self, amount_field: str = "amount") -> float:
        return round(
            sum(float(r.get(amount_field, 0)) for rows in self.partitions.values() for r in rows),
            2,
        )


def mask_sensitive(value: str) -> str:
    """Mask card numbers (keep last 4) and emails (keep domain)."""
    def _mask_pan(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return "*" * (len(digits) - 4) + digits[-4:] if len(digits) >= 13 else m.group(0)

    value = _PAN_RE.sub(_mask_pan, value)
    return _EMAIL_RE.sub(lambda m: "***@" + m.group(0).split("@", 1)[1], value)


def run_component_job(
    records: list[dict],
    *,
    required_fields: list[str],
    retention_days: int,
    run_date: date,
    partition_field: str = "region",
) -> JobResult:
    """Extract-compile-transform one assigned component's batch.

    - Dedupe on ``id`` keeping the latest ``updated_at`` copy.
    - Quarantine rows missing required fields (reason kept, never a
      silent drop).
    - Drop rows older than the retention window (privacy/retention).
    - Mask sensitive strings before anything is written downstream.
    - Partition output by ``partition_field`` for merge into a
      distributed store; re-running the same batch is idempotent
      because dedupe collapses re-delivered rows.
    """
    result = JobResult()
    cutoff = run_date - timedelta(days=retention_days)

    latest: dict[str, dict] = {}
    for rec in records:
        rid = str(rec.get("id", ""))
        if rid in latest:
            result.duplicates_removed += 1
            if str(rec.get("updated_at", "")) <= str(latest[rid].get("updated_at", "")):
                continue
        latest[rid] = rec

    for rec in latest.values():
        missing = [f for f in required_fields if rec.get(f) in (None, "")]
        if missing:
            result.quarantined.append({**rec, "_reason": f"missing {','.join(missing)}"})
            continue
        event_date = rec.get("event_date")
        if isinstance(event_date, date) and event_date < cutoff:
            result.expired_dropped += 1
            continue
        clean = {
            k: (mask_sensitive(v) if isinstance(v, str) else v) for k, v in rec.items()
        }
        key = str(clean.get(partition_field, "unknown"))
        result.partitions.setdefault(key, []).append(clean)
    return result


def scan_for_secrets(text: str) -> list[str]:
    """Lightweight vulnerability scan of code/config text.

    Returns the names of secret patterns found (never the secrets).
    A local stand-in for the scanning tools the posting mentions.
    """
    return [name for name, pat in _SECRET_PATTERNS.items() if pat.search(text)]


def triage_alert(kind: str, *, repeat_count: int = 1) -> str:
    """Decide: fix from guidance, or escalate. Unknown kinds escalate;
    a basic problem that keeps repeating escalates too."""
    if kind in _ESCALATE_ALWAYS:
        return "escalate"
    if kind in _BASIC_FIXABLE and repeat_count < 3:
        return "fix_basic"
    return "escalate"
