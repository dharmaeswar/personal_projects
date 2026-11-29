"""On-call incident triage from production signals.

A control-plane team runs an on-call rotation. This module turns raw
signals (error rate, failed reconciles) into a severity and an
incident record, so the rotation has one consistent triage rule
instead of a gut call at 3am. It is a demo: no real paging system
is called.
"""
from __future__ import annotations

from .models import DemandSample, Incident


def triage_severity(error_rate: float, failed_reconciles: int) -> str:
    """SEV1: service down. SEV2: degraded. SEV3: watch."""
    if error_rate >= 0.10 or failed_reconciles >= 3:
        return "SEV1"
    if error_rate >= 0.02 or failed_reconciles >= 1:
        return "SEV2"
    return "SEV3"


def raise_incident(
    sample: DemandSample, failed_reconciles: int = 0
) -> Incident | None:
    """Create an incident when signals cross the watch threshold."""
    severity = triage_severity(sample.error_rate, failed_reconciles)
    if severity == "SEV3" and sample.error_rate < 0.005:
        return None
    title = (
        f"Elevated errors on {sample.project_name}: "
        f"{sample.error_rate:.1%} error rate"
    )
    if failed_reconciles:
        title += f", {failed_reconciles} failed reconciles"
    return Incident(
        project_name=sample.project_name, title=title, severity=severity
    )
