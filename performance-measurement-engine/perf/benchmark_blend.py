"""Benchmark blending, drifted-allocation and custodian reconciliation diagnostics.

Mirrors the Performance Engineer workflow: a blended benchmark is built
from sleeve weights and component returns; actual sleeve allocations are
compared with their targets so drifted allocations are flagged; account
values are reconciled across the internal model and custodian data; and
a modelled-vs-actual return deviation is decomposed into a
benchmark-definition part, an allocation-drift part and a residual, with
an audit trail that names the largest contributor.

All inputs are plain numbers and dicts, all data is synthetic and
seeded, and every result carries the evidence for its finding — a
diagnostic never silently adjusts a number to make two sources agree.
"""

WEIGHT_TOLERANCE = 1e-9
# Breaks at or below this size (in basis points) are treated as noise;
# larger breaks go to review, and breaks over REVIEW_LIMIT_BPS are breaks.
REVIEW_LIMIT_BPS = 25.0


def blend_return(weights, component_returns):
    """Weighted blend of sleeve returns.

    weights and component_returns are dicts keyed by sleeve; weights
    must sum to 1. Returns the blended return as a decimal (0.076 = 7.6%).
    """
    if set(weights) != set(component_returns):
        raise ValueError("weights and returns must cover the same sleeves")
    total = sum(weights.values())
    if abs(total - 1.0) > WEIGHT_TOLERANCE:
        raise ValueError("weights must sum to 1, got %r" % (total,))
    for sleeve, weight in weights.items():
        if weight < 0.0 or weight > 1.0:
            raise ValueError("weight for %r out of range: %r" % (sleeve, weight))
    return sum(w * component_returns[s] for s, w in weights.items())


def check_blend_definition(weights, tolerance=WEIGHT_TOLERANCE):
    """Check a benchmark definition (sleeve -> weight).

    Returns a list of issue strings; an empty list means the definition
    is consistent: every weight in [0, 1] and the weights sum to 1.
    """
    issues = []
    for sleeve, weight in weights.items():
        if weight < 0.0:
            issues.append("sleeve %r has negative weight %.4f" % (sleeve, weight))
        if weight > 1.0:
            issues.append("sleeve %r has weight above 1: %.4f" % (sleeve, weight))
    total = sum(weights.values())
    if abs(total - 1.0) > tolerance:
        issues.append("weights sum to %.6f, not 1.0" % (total,))
    return issues


def drift_report(target_weights, actual_weights, threshold=0.03):
    """Per-sleeve allocation drift.

    Returns a list of dicts with sleeve, target, actual, drift
    (actual - target, in decimal) and flagged, where flagged means the
    absolute drift is over threshold (default 3 percentage points).
    """
    if set(target_weights) != set(actual_weights):
        raise ValueError("target and actual must cover the same sleeves")
    out = []
    for sleeve in target_weights:
        drift = actual_weights[sleeve] - target_weights[sleeve]
        out.append({"sleeve": sleeve, "target": target_weights[sleeve],
                    "actual": actual_weights[sleeve], "drift": drift,
                    "flagged": abs(drift) > threshold})
    return out


def reconcile_values(internal_values, custodian_values, tolerance_bps=5.0):
    """Reconcile account values across internal model and custodian data.

    internal_values and custodian_values are dicts keyed by account.
    Returns a list of dicts with account, internal, custodian, break
    (internal - custodian), bps (break relative to custodian, in basis
    points) and status: "ok" within tolerance, "review" up to
    REVIEW_LIMIT_BPS, "break" beyond it.
    """
    if set(internal_values) != set(custodian_values):
        raise ValueError("internal and custodian must cover the same accounts")
    out = []
    for account in internal_values:
        internal = internal_values[account]
        custodian = custodian_values[account]
        if custodian == 0:
            raise ValueError("custodian value is zero for %r" % (account,))
        brk = internal - custodian
        bps = brk / custodian * 10000.0
        if abs(bps) <= tolerance_bps:
            status = "ok"
        elif abs(bps) <= REVIEW_LIMIT_BPS:
            status = "review"
        else:
            status = "break"
        out.append({"account": account, "internal": internal,
                    "custodian": custodian, "break": brk, "bps": bps,
                    "status": status})
    return out


def diagnose_deviation(modeled_return, actual_return, definition_part, drift_part):
    """Decompose a modelled-vs-actual return deviation.

    definition_part is the slice explained by benchmark-definition
    differences, drift_part the slice explained by drifted allocations;
    the rest is residual. Returns an audit-trail dict with the
    deviation, the three parts, the largest contributor and a
    plain-language finding that states each part in basis points.
    """
    deviation = actual_return - modeled_return
    residual = deviation - definition_part - drift_part
    parts = {"benchmark_definition": definition_part,
             "allocation_drift": drift_part, "residual": residual}
    largest = max(parts, key=lambda k: abs(parts[k]))
    finding = ("Deviation of %.2f bps: benchmark definition explains %.2f bps, "
               "allocation drift %.2f bps, residual %.2f bps; largest "
               "contributor is %s."
               % (deviation * 10000, definition_part * 10000,
                  drift_part * 10000, residual * 10000,
                  largest.replace("_", " ")))
    return {"modeled_return": modeled_return, "actual_return": actual_return,
            "deviation": deviation, "parts": parts,
            "largest_contributor": largest, "finding": finding}


def data_quality_checks(records):
    """Data-quality checks over account records.

    Each record is a dict with account, date, market_value and return
    (return may be None). Returns a list of issue dicts with account,
    date, check and detail, covering missing market values, negative
    market values, missing returns and duplicate account/date records.
    """
    issues = []
    seen = set()
    for rec in records:
        key = (rec.get("account"), rec.get("date"))
        if key in seen:
            issues.append({"account": rec.get("account"), "date": rec.get("date"),
                           "check": "duplicate",
                           "detail": "duplicate account/date record"})
        seen.add(key)
        market_value = rec.get("market_value")
        if market_value is None:
            issues.append({"account": rec.get("account"), "date": rec.get("date"),
                           "check": "missing_value",
                           "detail": "market value is missing"})
        elif market_value < 0:
            issues.append({"account": rec.get("account"), "date": rec.get("date"),
                           "check": "negative_value",
                           "detail": "market value is negative: %r" % (market_value,)})
        if rec.get("return") is None:
            issues.append({"account": rec.get("account"), "date": rec.get("date"),
                           "check": "missing_return",
                           "detail": "return is missing"})
    return issues
