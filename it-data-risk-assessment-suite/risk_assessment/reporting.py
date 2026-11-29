"""Executive reporting: turn assessments, gaps, monitoring alerts and
issues into a plain-text report a stakeholder can read without the
code — risk counts by rating, top residual risks, gaps by severity,
monitoring alerts and overdue issues.
"""

from .assess import RATING_BANDS


def rating_counts(assessments):
    counts = {name: 0 for _, _, name in RATING_BANDS}
    for assessment in assessments:
        counts[assessment.rating] += 1
    return counts


def gap_counts(gaps):
    counts = {}
    for gap in gaps:
        counts[gap.severity] = counts.get(gap.severity, 0) + 1
    return counts


def build_report(assessments, gaps, alerts, issues, today, title):
    lines = [title, "=" * len(title), ""]
    counts = rating_counts(assessments)
    lines.append("Residual risk by rating: " + ", ".join(
        "%s %d" % (name, counts[name]) for _, _, name in RATING_BANDS))
    lines.append("")
    lines.append("Top residual risks:")
    for assessment in sorted(assessments,
                             key=lambda a: -a.residual_score)[:5]:
        lines.append("  - [%s] %s (%s): residual %.1f, inherent %d"
                     % (assessment.rating, assessment.risk_name,
                        assessment.domain, assessment.residual_score,
                        assessment.inherent_score))
    lines.append("")
    lines.append("Control gaps by severity: " + ", ".join(
        "%s %d" % (sev, n) for sev, n in sorted(gap_counts(gaps).items())))
    for gap in gaps:
        lines.append("  - [%s] %s (%s): %s Action: %s"
                     % (gap.severity, gap.control_id, gap.gap_type,
                        gap.detail, gap.action))
    lines.append("")
    lines.append("Continuous monitoring alerts (%d):" % len(alerts))
    for alert in alerts:
        lines.append("  - [%s] %s: %s" % (alert.kind, alert.kri_id,
                                          alert.detail))
    lines.append("")
    open_issues = [i for i in issues if i.status != "Closed"]
    overdue = [i for i in open_issues if i.is_overdue(today)]
    lines.append("Open issues: %d (%d overdue as of %s)"
                 % (len(open_issues), len(overdue), today.isoformat()))
    for issue in overdue:
        lines.append("  - [%s] %s, owner %s, %d days overdue"
                     % (issue.severity, issue.title, issue.owner,
                        issue.days_overdue(today)))
    lines.append("")
    return "\n".join(lines) + "\n"
