"""SOC alert triage for trust-intelligence detections (added Dec 10, 2026).

Turns raw detection alerts into a review queue a SOC can trust:
low-score alerts are suppressed as low-value noise, repeat alerts for
the same account and signature inside a dedupe window collapse to the
highest-scoring one, and what remains is ranked by risk with the top
contributing signals kept on each alert so an analyst sees *why* it
fired, not just that it fired.

All alerts here are synthetic. Nothing describes a real platform,
real users, or a real security operations centre.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Alert:
    alert_id: str
    account: str
    signature: str  # detection name, e.g. "impossible_travel"
    score: float  # model risk score in [0, 1]
    hour: float  # hours since epoch-ish origin, for dedupe windows
    contributors: tuple = ()  # top signals, strongest first

    def __post_init__(self):
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"score out of [0, 1]: {self.score}")


def triage_alerts(alerts, threshold=0.5, dedupe_window_hours=24.0):
    """Return a ranked SOC queue plus noise-reduction accounting.

    - Alerts scoring below ``threshold`` are suppressed (low-value).
    - Among the rest, alerts sharing (account, signature) whose hours
      fall within ``dedupe_window_hours`` of the kept alert collapse
      into it; the highest score in the window is the one kept.
    - The queue is sorted by score descending, ties by alert_id, so
      ordering is deterministic.
    """
    alerts = list(alerts)
    kept_candidates = [a for a in alerts if a.score >= threshold]
    suppressed_low = len(alerts) - len(kept_candidates)

    # Highest score first, so the first alert seen per key/window wins.
    kept_candidates.sort(key=lambda a: (-a.score, a.alert_id))
    queue, deduped = [], 0
    for alert in kept_candidates:
        duplicate = any(
            q.account == alert.account
            and q.signature == alert.signature
            and abs(q.hour - alert.hour) <= dedupe_window_hours
            for q in queue
        )
        if duplicate:
            deduped += 1
        else:
            queue.append(alert)

    by_signature = {}
    for alert in queue:
        by_signature[alert.signature] = by_signature.get(alert.signature, 0) + 1

    total = len(alerts)
    return {
        "queue": [
            {
                "alert_id": a.alert_id,
                "account": a.account,
                "signature": a.signature,
                "score": a.score,
                "hour": a.hour,
                "explanation": (
                    f"{a.signature} score {a.score:.2f}; top signals: "
                    + (", ".join(a.contributors) if a.contributors else "none recorded")
                ),
            }
            for a in queue
        ],
        "total_alerts": total,
        "queued": len(queue),
        "suppressed_low_value": suppressed_low,
        "deduped_repeats": deduped,
        "noise_reduction_rate": round(1 - len(queue) / total, 4) if total else 0.0,
        "queue_by_signature": dict(sorted(by_signature.items())),
    }
