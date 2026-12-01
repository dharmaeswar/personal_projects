"""Member-experience and operational KPI definitions.

Each function takes a list of contact dicts (see ``data.py``) and returns a
plain number or None when the denominator is empty. Definitions match the
ones a bank Operations Data Science team reports: NPS, CSAT, resolution
rate, member effort, first contact resolution, average handle time, contact
rate, escalation rate, manual review rate and processing turnaround time.
"""

import statistics


def _surveyed(contacts):
    return [c for c in contacts if c["surveyed"] and c["nps"] is not None]


def nps_score(contacts):
    """Net Promoter Score, -100..100 (promoters 9-10 minus detractors 0-6)."""
    s = _surveyed(contacts)
    if not s:
        return None
    promoters = sum(1 for c in s if c["nps"] >= 9)
    detractors = sum(1 for c in s if c["nps"] <= 6)
    return 100.0 * (promoters - detractors) / len(s)


def csat_mean(contacts):
    """Mean CSAT (1-5) over surveyed contacts."""
    s = [c for c in contacts if c["surveyed"] and c["csat"] is not None]
    return statistics.mean(c["csat"] for c in s) if s else None


def csat_top2_rate(contacts):
    """Share of surveyed contacts rating CSAT 4 or 5."""
    s = [c for c in contacts if c["surveyed"] and c["csat"] is not None]
    if not s:
        return None
    return sum(1 for c in s if c["csat"] >= 4) / len(s)


def resolution_rate(contacts):
    """Share of contacts resolved (self-serve containment or agent FCR)."""
    if not contacts:
        return None
    return sum(1 for c in contacts if c["resolved"]) / len(contacts)


def effort_mean(contacts):
    """Mean member effort (1-5, lower is easier) over surveyed contacts."""
    s = [c for c in contacts if c["surveyed"] and c["effort"] is not None]
    return statistics.mean(c["effort"] for c in s) if s else None


def fcr_rate(contacts):
    """First contact resolution rate over agent-handled contacts."""
    handled = [c for c in contacts if c["agent_handled"]]
    if not handled:
        return None
    return sum(1 for c in handled if c["first_contact_resolution"]) / len(handled)


def aht_mean(contacts):
    """Average handle time in seconds over agent-handled contacts."""
    handled = [c for c in contacts if c["agent_handled"]]
    return statistics.mean(c["handle_time_sec"] for c in handled) if handled else None


def contact_rate_per_1000(contacts, n_members):
    """Contacts per 1,000 members in the window."""
    if not n_members:
        return None
    return 1000.0 * len(contacts) / n_members


def escalation_rate(contacts):
    """Share of agent-handled contacts escalated."""
    handled = [c for c in contacts if c["agent_handled"]]
    if not handled:
        return None
    return sum(1 for c in handled if c["escalated"]) / len(handled)


def manual_review_rate(contacts):
    """Share of agent-handled contacts needing manual review."""
    handled = [c for c in contacts if c["agent_handled"]]
    if not handled:
        return None
    return sum(1 for c in handled if c["manual_review"]) / len(handled)


def turnaround_median(contacts):
    """Median processing turnaround time in hours."""
    if not contacts:
        return None
    return statistics.median(c["turnaround_hours"] for c in contacts)


def turnaround_mean(contacts):
    """Mean processing turnaround time in hours."""
    if not contacts:
        return None
    return statistics.mean(c["turnaround_hours"] for c in contacts)


def kpi_dashboard(contacts, n_members):
    """Return the full KPI dashboard as a dict of name -> value."""
    return {
        "n_contacts": len(contacts),
        "nps": nps_score(contacts),
        "csat_mean": csat_mean(contacts),
        "csat_top2_rate": csat_top2_rate(contacts),
        "resolution_rate": resolution_rate(contacts),
        "effort_mean": effort_mean(contacts),
        "fcr_rate": fcr_rate(contacts),
        "aht_sec": aht_mean(contacts),
        "contact_rate_per_1000": contact_rate_per_1000(contacts, n_members),
        "escalation_rate": escalation_rate(contacts),
        "manual_review_rate": manual_review_rate(contacts),
        "turnaround_median_hours": turnaround_median(contacts),
        "turnaround_mean_hours": turnaround_mean(contacts),
    }
