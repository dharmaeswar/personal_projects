"""Alpha-to-beta promotion gate and build-vs-buy scorecard.

Added Dec 11, 2026 for a Pfizer Translational AI Engineer application
(req 4962398-1): the posting owns promotion of internal AI tools from
alpha to beta, defines what "production-ready" means, builds the
evaluation harness that proves it, and evaluates commercial GenAI tools
against a build-vs-buy bar (capability, cost, security, scientific fit,
workflow readiness).

The gate consumes the summary dict produced by ``evaluate.benchmark``
and checks it against explicit fit-for-purpose thresholds. Every failed
check is named with its measured value and bar, so a HOLD verdict says
exactly what must improve before wider use. The scorecard is a plain
weighted comparison; it recommends, it does not decide — a human owns
the go/no-go, and the inputs are recorded so the call can be audited.
"""

DEFAULT_BARS = {
    "recall@3": 0.90,
    "groundedness": 1.00,
    "completeness": 0.90,
}

# A candidate must also not lose to the text-only baseline on recall:
# shipping a graph layer that retrieves worse than plain text search is
# a failure mode, not a feature.
BASELINE_MARGIN = 0.0


def promotion_gate(benchmark_result, bars=None):
    """Return {'verdict': 'PROMOTE'|'HOLD', 'checks': [...]}.

    Each check: name, measured, bar, passed. All checks must pass to
    promote from alpha to beta.
    """
    bars = dict(DEFAULT_BARS if bars is None else bars)
    summary = benchmark_result["summary"]["kg_rag"]
    baseline = benchmark_result["summary"]["text_only"]
    checks = []
    for metric, bar in sorted(bars.items()):
        measured = summary[metric]
        checks.append({
            "name": f"{metric} >= {bar}",
            "measured": measured,
            "bar": bar,
            "passed": measured >= bar,
        })
    margin = round(summary["recall@3"] - baseline["recall@3"], 3)
    checks.append({
        "name": "recall@3 not below text-only baseline",
        "measured": margin,
        "bar": BASELINE_MARGIN,
        "passed": margin >= BASELINE_MARGIN,
    })
    checks.append({
        "name": "no silent abstentions on answerable questions",
        "measured": summary["abstentions"],
        "bar": 0,
        "passed": summary["abstentions"] == 0,
    })
    verdict = "PROMOTE" if all(c["passed"] for c in checks) else "HOLD"
    return {"verdict": verdict, "checks": checks}


BUILD_VS_BUY_CRITERIA = (
    "capability", "cost", "security", "scientific_fit",
    "workflow_readiness",
)


def build_vs_buy(build_scores, buy_scores, weights=None):
    """Weighted build-vs-buy comparison on 0-5 scores per criterion.

    Returns totals, the per-criterion deltas, and a recommendation.
    Ties recommend BUY: maintaining an internal tool is the costlier
    default, so build must win outright to be recommended.
    """
    weights = weights or {c: 1.0 for c in BUILD_VS_BUY_CRITERIA}
    for label, scores in (("build", build_scores), ("buy", buy_scores)):
        missing = [c for c in BUILD_VS_BUY_CRITERIA if c not in scores]
        if missing:
            raise ValueError(f"{label} scores missing criteria: {missing}")
        for c in BUILD_VS_BUY_CRITERIA:
            if not 0 <= scores[c] <= 5:
                raise ValueError(f"{label} score for {c} must be 0-5")
    total_weight = sum(weights[c] for c in BUILD_VS_BUY_CRITERIA)
    build_total = round(
        sum(build_scores[c] * weights[c]
            for c in BUILD_VS_BUY_CRITERIA) / total_weight, 3)
    buy_total = round(
        sum(buy_scores[c] * weights[c]
            for c in BUILD_VS_BUY_CRITERIA) / total_weight, 3)
    return {
        "build_total": build_total,
        "buy_total": buy_total,
        "deltas": {c: build_scores[c] - buy_scores[c]
                   for c in BUILD_VS_BUY_CRITERIA},
        "recommendation": "BUILD" if build_total > buy_total else "BUY",
    }
