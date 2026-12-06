"""Monitoring and alerts for privacy-rights workflows.

Alert rules (the operational side of the JD: "tests, monitoring,
alerts, and operational documentation"):

- SLA breach: a request past its CCPA (45-day) or GDPR (30-day)
  deadline while not fulfilled is ``critical``; 5 or fewer days left
  is a ``warning`` so on-call sees it before it breaches.
- Failed request: a request in state ``failed`` is ``critical`` —
  a step exhausted its retries and a human must intervene.
- Rejected request: a request rejected on identity is a ``warning``
  — expected for bad requests, but worth watching for a spike.

``health_summary`` rolls a set of requests into the numbers an
on-call dashboard needs: counts by state, overdue requests, and the
alert list. All inputs are plain values, so the rules are unit-testable
without any monitoring stack; a production deployment would feed these
alerts into the team's pager and dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .workflow import PrivacyRequest

SLA_WARNING_DAYS = 5


@dataclass(frozen=True)
class Alert:
    severity: str  # info | warning | critical
    rule: str
    message: str
    request_id: str


def check_sla(request: PrivacyRequest, today_day: int) -> List[Alert]:
    """SLA alerts for one request."""
    if request.state == "fulfilled":
        return []
    remaining = request.days_remaining(today_day)
    if remaining < 0:
        return [Alert("critical", "sla-breach",
                      f"request {request.request_id} is {-remaining} day(s) past its "
                      f"{request.regulation} deadline (day {request.sla_deadline_day()})",
                      request.request_id)]
    if remaining <= SLA_WARNING_DAYS:
        return [Alert("warning", "sla-at-risk",
                      f"request {request.request_id} has {remaining} day(s) left "
                      f"before its {request.regulation} deadline",
                      request.request_id)]
    return []


def check_failure(request: PrivacyRequest) -> List[Alert]:
    """Failure / rejection alerts for one request."""
    if request.state == "failed":
        return [Alert("critical", "request-failed",
                      f"request {request.request_id} failed: a workflow step "
                      f"exhausted its retries",
                      request.request_id)]
    if request.state == "rejected":
        return [Alert("warning", "request-rejected",
                      f"request {request.request_id} was rejected: identity "
                      f"could not be verified",
                      request.request_id)]
    return []


def collect_alerts(requests: List[PrivacyRequest], today_day: int) -> List[Alert]:
    """All alerts for a set of requests, critical first."""
    alerts: List[Alert] = []
    for request in requests:
        alerts.extend(check_sla(request, today_day))
        alerts.extend(check_failure(request))
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(alerts, key=lambda a: order[a.severity])


def health_summary(requests: List[PrivacyRequest], today_day: int) -> Dict[str, object]:
    """Dashboard numbers for a set of requests on a given day."""
    by_state: Dict[str, int] = {}
    for request in requests:
        by_state[request.state] = by_state.get(request.state, 0) + 1
    alerts = collect_alerts(requests, today_day)
    return {
        "total_requests": len(requests),
        "by_state": by_state,
        "overdue": sum(1 for r in requests
                       if r.state != "fulfilled" and r.days_remaining(today_day) < 0),
        "alerts_total": len(alerts),
        "alerts_critical": sum(1 for a in alerts if a.severity == "critical"),
        "alerts_warning": sum(1 for a in alerts if a.severity == "warning"),
        "alerts": [{"severity": a.severity, "rule": a.rule,
                    "message": a.message, "request_id": a.request_id}
                   for a in alerts],
    }
