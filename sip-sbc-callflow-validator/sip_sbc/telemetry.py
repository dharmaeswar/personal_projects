"""Voice-platform telemetry: answer-seizure ratio, post-dial delay, setup
success, failure-cause breakdown and a simple MOS estimate from loss/jitter."""
from __future__ import annotations
from dataclasses import dataclass
from collections import Counter


@dataclass
class CallRecord:
    call_id: str
    final_code: int          # final SIP response code for the INVITE
    post_dial_delay_s: float = 0.0   # INVITE -> first 180/183
    duration_s: float = 0.0
    packet_loss_pct: float = 0.0
    jitter_ms: float = 0.0


def mos_estimate(loss_pct: float, jitter_ms: float) -> float:
    """Crude E-model style estimate clamped to the 1.0-4.5 MOS scale."""
    r = 93.2 - 2.5 * loss_pct - 0.35 * max(0.0, jitter_ms - 20.0)
    r = max(0.0, min(100.0, r))
    mos = 1.0 + 0.035 * r + 7e-6 * r * (r - 60.0) * (100.0 - r)
    return round(max(1.0, min(4.5, mos)), 2)


def summarize(records: list[CallRecord]) -> dict:
    if not records:
        return {"calls": 0, "answered": 0, "asr_pct": 0.0, "avg_pdd_s": 0.0,
                "avg_duration_s": 0.0, "avg_mos": 0.0, "failures": {}}
    answered = [r for r in records if 200 <= r.final_code < 300]
    failures = Counter(r.final_code for r in records if r.final_code >= 300)
    return {
        "calls": len(records),
        "answered": len(answered),
        "asr_pct": round(100.0 * len(answered) / len(records), 1),
        "avg_pdd_s": round(sum(r.post_dial_delay_s for r in records) / len(records), 2),
        "avg_duration_s": round(
            sum(r.duration_s for r in answered) / len(answered), 1) if answered else 0.0,
        "avg_mos": round(sum(mos_estimate(r.packet_loss_pct, r.jitter_ms)
                             for r in answered) / len(answered), 2) if answered else 0.0,
        "failures": dict(sorted(failures.items())),
    }
