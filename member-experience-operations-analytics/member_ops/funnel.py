"""Funnel, cohort and segmentation analysis for member contacts."""

from .kpis import (resolution_rate, fcr_rate, csat_mean, effort_mean,
                   aht_mean)


def funnel(contacts):
    """Contact journey funnel: contacts -> contained -> agent -> resolved.

    Returns a list of (stage, count, share_of_contacts) rows.
    """
    n = len(contacts)
    contained = sum(1 for c in contacts if c["contained"])
    handled = sum(1 for c in contacts if c["agent_handled"])
    resolved = sum(1 for c in contacts if c["resolved"])
    surveyed = sum(1 for c in contacts if c["surveyed"])
    if n == 0:
        return []
    return [
        ("contacts", n, 1.0),
        ("contained_in_self_serve", contained, contained / n),
        ("handled_by_agent", handled, handled / n),
        ("resolved", resolved, resolved / n),
        ("surveyed", surveyed, surveyed / n),
    ]


def repeat_contact_rate(contacts):
    """Share of contacted members who contacted more than once."""
    counts = {}
    for c in contacts:
        counts[c["member_id"]] = counts.get(c["member_id"], 0) + 1
    if not counts:
        return None
    repeaters = sum(1 for v in counts.values() if v > 1)
    return repeaters / len(counts)


def cohort_repeat_rate(contacts, window_weeks=4):
    """Repeat-contact rate by first-contact week cohort.

    For each week, the cohort is the members whose first contact fell in
    that week; the value is the share of those members with another contact
    within ``window_weeks`` weeks. Returns {week: rate}.
    """
    first_week = {}
    by_member = {}
    for c in contacts:
        by_member.setdefault(c["member_id"], []).append(c)
        first_week[c["member_id"]] = min(
            first_week.get(c["member_id"], c["week"]), c["week"])
    cohorts = {}
    for member_id, cs in by_member.items():
        w0 = first_week[member_id]
        later = any(w0 < c["week"] <= w0 + window_weeks for c in cs)
        cohorts.setdefault(w0, [0, 0])
        cohorts[w0][1] += 1
        if later:
            cohorts[w0][0] += 1
    return {w: rep / tot for w, (rep, tot) in sorted(cohorts.items())
            if tot > 0}


def segment_table(contacts, by="product"):
    """KPI table split by one dimension (product, channel or intent).

    Returns {segment: {n, resolution_rate, fcr_rate, csat_mean,
    effort_mean, aht_sec}}.
    """
    groups = {}
    for c in contacts:
        groups.setdefault(c[by], []).append(c)
    table = {}
    for key in sorted(groups):
        cs = groups[key]
        table[key] = {
            "n": len(cs),
            "resolution_rate": resolution_rate(cs),
            "fcr_rate": fcr_rate(cs),
            "csat_mean": csat_mean(cs),
            "effort_mean": effort_mean(cs),
            "aht_sec": aht_mean(cs),
        }
    return table
