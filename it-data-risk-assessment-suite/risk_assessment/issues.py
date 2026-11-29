"""Issue remediation tracking: open findings, due dates, overdue
detection and closure validation.

An issue stays open until closure evidence is recorded and validated;
closing an issue without evidence is rejected, so the tracker cannot
be gamed by marking things done. Overdue issues are the ones that
belong in the executive report.
"""

from dataclasses import dataclass, field
from datetime import date

VALID_STATUSES = ("Open", "In Progress", "Pending Validation", "Closed")


@dataclass
class Issue:
    issue_id: str
    title: str
    severity: str
    owner: str
    due: date
    status: str = "Open"
    closure_evidence: str = ""

    def is_overdue(self, today):
        return self.status != "Closed" and self.due < today

    def days_overdue(self, today):
        if not self.is_overdue(today):
            return 0
        return (today - self.due).days


def close_issue(issue, evidence, today=None):
    """Close an issue only when closure evidence is supplied.

    Returns an error string when the close is refused, else None.
    """
    if issue.status == "Closed":
        return "issue %s is already closed" % issue.issue_id
    if not evidence.strip():
        return ("issue %s cannot close without closure evidence "
                "(test result, screenshot or ticket reference)"
                % issue.issue_id)
    issue.status = "Closed"
    issue.closure_evidence = evidence.strip()
    return None


def validate_closure(issue):
    """Second-line validation of a closed issue; returns problems."""
    problems = []
    if issue.status == "Closed" and not issue.closure_evidence.strip():
        problems.append("closed without closure evidence")
    if issue.status not in VALID_STATUSES:
        problems.append("unknown status %r" % issue.status)
    return problems


def overdue_issues(issues, today):
    """Overdue open issues, most severe and longest overdue first."""
    severity_rank = {"Critical": 0, "High": 1, "Moderate": 2, "Low": 3}
    overdue = [i for i in issues if i.is_overdue(today)]
    overdue.sort(key=lambda i: (severity_rank.get(i.severity, 9),
                                -i.days_overdue(today)))
    return overdue


def issue_summary(issues, today):
    """Counts by status plus the overdue count."""
    summary = {status: 0 for status in VALID_STATUSES}
    for issue in issues:
        summary[issue.status] = summary.get(issue.status, 0) + 1
    summary["Overdue"] = len(overdue_issues(issues, today))
    return summary
