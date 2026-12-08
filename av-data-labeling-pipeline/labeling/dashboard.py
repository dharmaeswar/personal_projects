"""Efficiency dashboard: how fast is labeling, and where does time go?

Human labeling costs minutes per frame; reviewing a pre-labeled frame costs
less; an auto-accepted frame costs nothing. The dashboard turns the routing
result and QA result into the numbers an ML team watches: frames per hour,
share of frames needing a human, QA pass rate, and the estimated labeling
hours saved versus labeling everything by hand.
"""
HUMAN_LABEL_MIN = 6.0
HUMAN_REVIEW_MIN = 2.0


def dashboard(frames, routing, qa):
    n = len(frames)
    human_frames = routing["routes"]["human-review"] \
        + routing["routes"]["human-label"]
    minutes = (routing["routes"]["human-label"] * HUMAN_LABEL_MIN
               + routing["routes"]["human-review"] * HUMAN_REVIEW_MIN)
    baseline = n * HUMAN_LABEL_MIN
    saved = baseline - minutes
    return {
        "frames": n,
        "boxes": sum(len(f.boxes) for f in frames),
        "auto_accept_rate": round(routing["auto_accept_rate"], 3),
        "human_share": round(routing["human_share"], 3),
        "qa_pass_rate": qa["pass_rate"],
        "human_minutes": round(minutes, 1),
        "baseline_minutes": round(baseline, 1),
        "minutes_saved": round(saved, 1),
        "time_saved_pct": round(100 * saved / baseline, 1) if baseline else 0.0,
        "frames_per_human_hour": round(60 * n / minutes, 1) if minutes else 0.0,
    }


def render(report):
    lines = [
        "AV data-labeling efficiency dashboard",
        "  frames: %d  boxes: %d" % (report["frames"], report["boxes"]),
        "  auto-accept rate: %.1f%%" % (100 * report["auto_accept_rate"]),
        "  frames needing a human: %.1f%%" % (100 * report["human_share"]),
        "  QA pass rate: %.1f%%" % (100 * report["qa_pass_rate"]),
        "  human time: %.1f min (baseline %.1f min) -> %.1f%% saved"
        % (report["human_minutes"], report["baseline_minutes"],
           report["time_saved_pct"]),
        "  throughput: %.1f frames per human hour"
        % report["frames_per_human_hour"],
    ]
    return "\n".join(lines)
