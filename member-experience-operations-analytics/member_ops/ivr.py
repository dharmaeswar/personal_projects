"""IVR and conversational-AI experience evaluation.

Measures how well self-serve channels (IVR, chatbot) resolve member needs
without an agent: containment, deflection, fallback, task completion by
intent, and member effort by channel.
"""

from .data import SELF_SERVE


def _self_serve(contacts):
    return [c for c in contacts if c["channel"] in SELF_SERVE]


def containment_rate(contacts):
    """Share of self-serve contacts resolved without reaching an agent."""
    ss = _self_serve(contacts)
    if not ss:
        return None
    return sum(1 for c in ss if c["contained"]) / len(ss)


def deflection_rate(contacts):
    """Share of ALL contacts contained in self-serve (agent load avoided)."""
    if not contacts:
        return None
    return sum(1 for c in contacts if c["contained"]) / len(contacts)


def fallback_rate(contacts):
    """Share of self-serve contacts that fall through to an agent."""
    rate = containment_rate(contacts)
    return 1.0 - rate if rate is not None else None


def task_completion_by_intent(contacts):
    """Containment rate per intent over self-serve contacts."""
    ss = _self_serve(contacts)
    groups = {}
    for c in ss:
        groups.setdefault(c["intent"], []).append(c)
    out = {}
    for intent in sorted(groups):
        cs = groups[intent]
        out[intent] = {
            "n": len(cs),
            "containment_rate": sum(1 for c in cs if c["contained"]) / len(cs),
            "resolution_rate": sum(1 for c in cs if c["resolved"]) / len(cs),
        }
    return out


def effort_by_channel(contacts):
    """Mean member effort (1-5, lower is easier) per channel, surveyed only."""
    groups = {}
    for c in contacts:
        if c["surveyed"] and c["effort"] is not None:
            groups.setdefault(c["channel"], []).append(c["effort"])
    import statistics
    return {ch: {"n": len(v), "effort_mean": statistics.mean(v)}
            for ch, v in sorted(groups.items())}


def ivr_report(contacts):
    """Full IVR / conversational-AI evaluation as a dict."""
    return {
        "containment_rate": containment_rate(contacts),
        "deflection_rate": deflection_rate(contacts),
        "fallback_rate": fallback_rate(contacts),
        "task_completion_by_intent": task_completion_by_intent(contacts),
        "effort_by_channel": effort_by_channel(contacts),
    }
