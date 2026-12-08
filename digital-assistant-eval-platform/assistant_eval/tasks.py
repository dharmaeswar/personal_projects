"""Conversational product metrics: task success, containment, deflection.

Core conversational metrics for the assistant: task success rate (the
assistant understood the request, took the right action, finished the
job), containment (resolved without a human support contact), support
deflection, and the offline-vs-real-behaviour checks — retry and
abandonment rates — that show whether offline scores match what users
actually do.
"""


def task_metrics(conversations):
    """Compute conversational metrics over a set of evaluated conversations."""
    n = len(conversations)
    if n == 0:
        return {}
    success = sum(1 for c in conversations if c["human"]["task_success"])
    contained = sum(1 for c in conversations if not c["support_contact"])
    # Deflection: the user did not need support after using the assistant.
    deflected = sum(1 for c in conversations
                    if c["human"]["task_success"] and not c["support_contact"])
    multi_turn = sum(1 for c in conversations if len(c["turns"]) > 2)
    multi_success = sum(1 for c in conversations
                        if len(c["turns"]) > 2 and c["human"]["task_success"])
    retries = sum(c["retries"] for c in conversations)
    abandoned = sum(1 for c in conversations if c["abandoned"])
    return {
        "n": n,
        "task_success_rate": round(success / n, 3),
        "containment_rate": round(contained / n, 3),
        "support_deflection_rate": round(deflected / n, 3),
        "multi_turn_rate": round(multi_turn / n, 3),
        "multi_turn_success_rate": round(multi_success / multi_turn, 3) if multi_turn else 0.0,
        "retry_rate": round(retries / n, 3),
        "abandonment_rate": round(abandoned / n, 3),
    }


def offline_online_gap(offline_scores, conversations):
    """Check whether offline scores match real user behaviour.

    Offline pass rate vs the observed retry/abandonment rates: if the
    offline score says the assistant is fine but users keep retrying or
    abandoning, the evaluation — not the score — is wrong.
    """
    if not offline_scores or not conversations:
        return {}
    offline_pass = sum(1 for s in offline_scores if s >= 0.7) / len(offline_scores)
    behaviour_fail = sum(1 for c in conversations
                         if c["retries"] > 0 or c["abandoned"]) / len(conversations)
    return {
        "offline_pass_rate": round(offline_pass, 3),
        "behaviour_failure_rate": round(behaviour_fail, 3),
        "gap": round(abs(offline_pass - (1 - behaviour_fail)), 3),
    }
