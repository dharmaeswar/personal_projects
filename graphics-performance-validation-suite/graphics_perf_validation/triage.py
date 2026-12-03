"""Automated triage for performance bottleneck analysis.

Compares current run statistics against a baseline and flags
regressions, then classifies the likely bottleneck from the modeled
cost breakdown so a human starts debugging in the right place.
"""

# A regression is flagged when p95 (or mean, if p95 is missing) grows by
# more than this fraction over the baseline.
REGRESSION_THRESHOLD = 0.05


def detect_regression(current, baseline, threshold=REGRESSION_THRESHOLD):
    """Return a dict describing whether ``current`` regressed vs ``baseline``.

    Both arguments are stats dicts from ``measurement.post_process``.
    ``change_pct`` is the p95 change; ``regressed`` is True when it exceeds
    the threshold. Returns None when the baseline has no usable statistic.
    """
    base = baseline.get("p95_ms") or baseline.get("mean_ms")
    cur = current.get("p95_ms") or current.get("mean_ms")
    if not base or not cur:
        return None
    change = (cur - base) / base
    return {"regressed": change > threshold, "change_pct": round(change * 100.0, 2),
            "baseline_p95_ms": round(base, 3), "current_p95_ms": round(cur, 3)}


def classify_bottleneck(breakdown_ms):
    """Classify the likely bottleneck from a cost breakdown.

    The stage with the largest share wins when it is over half the frame;
    otherwise the frame is mixed and the top two stages are named.
    """
    total = sum(breakdown_ms.values())
    if total <= 0:
        return "unknown: zero modeled frame time"
    shares = {k: v / total for k, v in breakdown_ms.items()}
    ranked = sorted(shares.items(), key=lambda kv: -kv[1])
    top, top_share = ranked[0]
    labels = {"vertex_ms": "vertex/setup-bound", "fragment_ms": "fragment (shader) compute-bound",
              "memory_ms": "memory-bandwidth-bound", "setup_ms": "setup-bound"}
    if top_share > 0.5:
        return "%s (%.0f%% of frame)" % (labels[top], top_share * 100)
    second = ranked[1][0]
    return "mixed: %s + %s (%.0f%% / %.0f%% of frame)" % (
        labels[top], labels[second], shares[top] * 100, shares[second] * 100)


def triage(results, baselines, threshold=REGRESSION_THRESHOLD):
    """Triage a full results matrix against baselines.

    Returns a list of findings, one per (workload, environment), each with
    the regression verdict and the bottleneck classification.
    """
    findings = []
    for key in sorted(results):
        stats = results[key]
        finding = {"workload": stats["workload"], "environment": stats["environment"],
                   "bottleneck": classify_bottleneck(stats["breakdown_ms"])}
        base = baselines.get(key)
        finding["regression"] = detect_regression(stats, base, threshold) if base else None
        findings.append(finding)
    return findings
