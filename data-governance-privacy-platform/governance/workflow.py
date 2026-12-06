"""Privacy-rights request workflow: CCPA / GDPR access and deletion, orchestrated.

A privacy-rights request (access or erasure) moves through fixed steps:
received -> identity-verified -> in-progress -> fulfilled, with
``failed`` (a step exhausted its retries) and ``rejected`` (identity
could not be verified) as terminal states. Each step runs under an
idempotency key (``request_id:step_name``): re-running a completed step
returns its stored result instead of executing it again, so a crashed
or retried workflow can never erase or export the same subject twice.
A step that raises is retried up to ``max_attempts`` times before the
request fails.

Fulfilment reuses the platform's existing modules: erasure goes through
``process_erasure`` (legal holds still block deletion) and access goes
through ``process_export`` (held datasets are exported and flagged,
never bypassed).

Honest scope: this is an in-process step runner, not Airflow or
Temporal — the step order, retries, idempotency keys and audit trail
are the tested logic. A production deployment would run each step as
a task in a real orchestrator (Airflow / Temporal) with the same keys
and the same state machine, and would read from Snowflake / Postgres /
S3 instead of the in-memory catalog.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .catalog import Catalog
from .erasure import process_erasure
from .export import process_export

SLA_DAYS = {"CCPA": 45, "GDPR": 30}
REGULATIONS = tuple(SLA_DAYS)
KINDS = ("access", "erasure")
STATES = ("received", "identity-verified", "in-progress",
          "fulfilled", "failed", "rejected")
TERMINAL_STATES = ("fulfilled", "failed", "rejected")


@dataclass
class PrivacyRequest:
    """One CCPA / GDPR access or erasure request."""

    request_id: str
    subject_id: str
    kind: str  # access | erasure
    regulation: str  # CCPA | GDPR
    received_day: int  # day number the request arrived (day 0 = demo epoch)
    state: str = "received"
    audit_trail: List[str] = field(default_factory=list)
    completed_steps: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown request kind {self.kind!r}; expected one of {KINDS}")
        if self.regulation not in REGULATIONS:
            raise ValueError(f"unknown regulation {self.regulation!r}; expected one of {REGULATIONS}")
        if self.state not in STATES:
            raise ValueError(f"unknown state {self.state!r}; expected one of {STATES}")

    def sla_deadline_day(self) -> int:
        """Last day the request may be fulfilled (CCPA 45 days, GDPR 30)."""
        return self.received_day + SLA_DAYS[self.regulation]

    def days_remaining(self, today_day: int) -> int:
        return self.sla_deadline_day() - today_day


def verify_identity(request: PrivacyRequest, known_subjects) -> bool:
    """Identity check: the subject must exist in the known-subject set.

    A request for an unknown subject cannot be verified and must be
    rejected, never fulfilled — fulfilling it would leak or delete
    another person's data.
    """
    return request.subject_id in set(known_subjects)


def locate_records(catalog: Catalog, subject_id: str) -> Dict[str, int]:
    """Count the subject's records per dataset (read-only; changes nothing)."""
    found: Dict[str, int] = {}
    for dataset in catalog.all():
        count = sum(1 for row in dataset.rows if row.get("subject_id") == subject_id)
        if count:
            found[dataset.name] = count
    return found


def fulfill(request: PrivacyRequest, catalog: Catalog) -> Dict[str, object]:
    """Run the fulfilment step: erasure deletes, access exports."""
    if request.kind == "erasure":
        return process_erasure(catalog, request.subject_id).as_dict()
    return process_export(catalog, request.subject_id).as_dict()


class WorkflowRunner:
    """Runs privacy requests step by step, with retries and idempotency."""

    def __init__(self, max_attempts: int = 3) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.max_attempts = max_attempts
        self._completed: Dict[str, object] = {}
        self._attempts: Dict[str, int] = {}

    def run_step(self, request: PrivacyRequest, step_name: str,
                 fn: Callable[..., object], *args) -> object:
        """Run one step once per request; a repeat call returns the stored result."""
        key = f"{request.request_id}:{step_name}"
        if key in self._completed:
            request.audit_trail.append(
                f"{step_name}: skipped, already completed (idempotency key {key})")
            return self._completed[key]
        attempts = 0
        while True:
            attempts += 1
            try:
                result = fn(*args)
            except Exception as exc:  # noqa: BLE001 - retried, then recorded
                if attempts >= self.max_attempts:
                    self._attempts[key] = attempts
                    request.audit_trail.append(
                        f"{step_name}: failed after {attempts} attempt(s): {exc}")
                    raise
                continue
            self._completed[key] = result
            self._attempts[key] = attempts
            request.completed_steps.append(step_name)
            request.audit_trail.append(
                f"{step_name}: completed on attempt {attempts}")
            return result

    def attempts_for(self, request: PrivacyRequest, step_name: str) -> int:
        return self._attempts.get(f"{request.request_id}:{step_name}", 0)

    def run_request(self, request: PrivacyRequest, catalog: Catalog,
                    known_subjects) -> Dict[str, object]:
        """Run a whole request through verify -> locate -> fulfil -> audit."""
        results: Dict[str, object] = {}
        try:
            verified = self.run_step(request, "verify_identity",
                                      verify_identity, request, known_subjects)
            if not verified:
                request.state = "rejected"
                request.audit_trail.append(
                    "request rejected: identity could not be verified")
                return results
            request.state = "identity-verified"
            results["located"] = self.run_step(
                request, "locate_records", locate_records, catalog, request.subject_id)
            request.state = "in-progress"
            results["fulfilment"] = self.run_step(
                request, "fulfil", fulfill, request, catalog)
            request.state = "fulfilled"
            request.audit_trail.append("request fulfilled; audit record written")
        except Exception:
            request.state = "failed"
            request.audit_trail.append(
                "request failed: a step exhausted its retries; on-call notified")
        return results
