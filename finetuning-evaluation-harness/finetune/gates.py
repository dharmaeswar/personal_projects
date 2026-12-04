"""Regression gate: a fine-tuned checkpoint ships only if it is better
overall and no horizon slice got meaningfully worse."""


def regression_gate(base, tuned, min_gain=0.02, max_slice_regression=0.01):
    """Compare two evaluate() reports. Returns a decision dict."""
    gain = tuned["accuracy"] - base["accuracy"]
    reasons = []
    if gain < min_gain:
        reasons.append(
            f"overall gain {gain:+.3f} is below the required +{min_gain:.3f}"
        )
    for name, base_acc in base["slices"].items():
        tuned_acc = tuned["slices"][name]
        drop = base_acc - tuned_acc
        if drop > max_slice_regression:
            reasons.append(
                f"{name}-horizon accuracy fell {drop:.3f} "
                f"({base_acc:.3f} -> {tuned_acc:.3f}), over the "
                f"{max_slice_regression:.3f} limit"
            )
    decision = "SHIP" if not reasons else "HOLD"
    return {
        "decision": decision,
        "overall_gain": gain,
        "reasons": reasons,
    }
