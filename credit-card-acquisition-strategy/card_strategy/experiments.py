"""Champion / challenger policy experiments (A/B tests).

Both policies are evaluated on the SAME synthetic portfolio, so the
difference is the policy, not the applicant mix. Significance uses a
two-proportion z-test implemented from first principles (normal CDF via
math.erf); no statistics package is needed.
"""
import math

Z_95 = 1.96


def norm_cdf(z):
    """Standard normal CDF via the error function."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def two_proportion_ztest(success_a, n_a, success_b, n_b):
    """Two-sided z-test for a difference in proportions.

    Returns (z, p_value). Returns (0.0, 1.0) when either arm is empty.
    """
    if n_a == 0 or n_b == 0:
        return 0.0, 1.0
    p_a = success_a / n_a
    p_b = success_b / n_b
    pooled = (success_a + success_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1.0 - pooled) * (1.0 / n_a + 1.0 / n_b))
    if se == 0.0:
        return 0.0, 1.0
    z = (p_b - p_a) / se
    p_value = 2.0 * (1.0 - norm_cdf(abs(z)))
    return round(z, 4), round(p_value, 6)


def summarize(decisions, applications):
    """Portfolio-level outcome of one policy: rates, lines, P&L."""
    by_id = {a["applicant_id"]: a for a in applications}
    approved = [d for d in decisions if d["approved"]]
    n = len(decisions)
    n_approved = len(approved)
    defaults = sum(
        1 for d in approved if by_id[d["applicant_id"]]["defaulted"]
    )
    return {
        "applications": n,
        "approved": n_approved,
        "approval_rate": round(n_approved / n, 6) if n else 0.0,
        "defaults": defaults,
        "loss_rate": round(defaults / n_approved, 6) if n_approved else 0.0,
        "avg_credit_line": round(
            sum(d["credit_line"] for d in approved) / n_approved, 2
        )
        if n_approved
        else 0.0,
        "expected_net_revenue_per_approved": round(
            sum(d["expected_net_revenue"] for d in approved) / n_approved, 2
        )
        if n_approved
        else 0.0,
        "realized_net_revenue_per_approved": round(
            sum(d["realized_net_revenue"] for d in approved) / n_approved, 2
        )
        if n_approved
        else 0.0,
    }


def evaluate_experiment(champion, challenger, applications):
    """Compare challenger vs champion and recommend rollout or hold.

    Rollout only when the challenger earns more expected net revenue per
    approved account AND its loss rate is not significantly higher at the
    95% level. Anything else is a hold, with the reason stated.
    """
    champ = summarize(champion, applications)
    chall = summarize(challenger, applications)
    _, approval_p = two_proportion_ztest(
        champ["approved"], champ["applications"],
        chall["approved"], chall["applications"],
    )
    _, loss_p = two_proportion_ztest(
        champ["defaults"], champ["approved"],
        chall["defaults"], chall["approved"],
    )
    revenue_gain = round(
        chall["expected_net_revenue_per_approved"]
        - champ["expected_net_revenue_per_approved"],
        2,
    )
    loss_higher = chall["loss_rate"] > champ["loss_rate"]
    loss_significant = loss_p < 0.05 and loss_higher
    if revenue_gain > 0 and not loss_significant:
        recommendation = "ROLLOUT"
        reason = (
            "Challenger earns more expected net revenue per approved "
            "account and its loss rate is not significantly higher."
        )
    else:
        recommendation = "HOLD"
        if revenue_gain <= 0:
            reason = (
                "Challenger does not earn more expected net revenue per "
                "approved account than the champion."
            )
        else:
            reason = (
                "Challenger earns more, but its loss rate is significantly "
                "higher at the 95% level, so the gain is not worth the risk."
            )
    return {
        "champion": champ,
        "challenger": chall,
        "approval_rate_p_value": approval_p,
        "loss_rate_p_value": loss_p,
        "expected_revenue_gain_per_approved": revenue_gain,
        "loss_rate_significantly_higher": loss_significant,
        "recommendation": recommendation,
        "reason": reason,
    }
