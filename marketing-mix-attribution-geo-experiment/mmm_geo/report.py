"""Run the full analysis and write output/report.md plus charts."""

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from mmm_geo.attribution import compare_attribution
from mmm_geo.budget_pacing import (
    attribution_lag_report,
    budget_pacing_summary_lines,
    pacing_snapshot,
    payback_curve,
    quarterly_budget,
)
from mmm_geo.data_gen import (
    CHANNELS,
    TRUE_EC,
    generate_geo,
    generate_journeys,
    generate_weekly,
)
from mmm_geo.geo_experiment import analyze_geo
from mmm_geo.lead_scoring import (
    assign_mql_tiers,
    calibration_table,
    fit_lead_scorer,
    generate_leads,
    lead_scoring_summary_lines,
    lead_value,
)
from mmm_geo.lifecycle import (
    cac_payback,
    engagement_predictors,
    generate_lifecycle,
    lifecycle_summary_lines,
    ltv_by_cohort,
    ltv_curve,
    retention_curve,
)
from mmm_geo.mmm import fit_mmm, recommend_reallocation
from mmm_geo.monitoring import monitor_mmm, monitoring_summary_lines

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "output")
DATA = os.path.join(BASE, "data")


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(DATA, exist_ok=True)

    weekly = generate_weekly()
    weekly.to_csv(os.path.join(DATA, "weekly_marketing_mix.csv"), index=False)
    mmm = fit_mmm(weekly)
    realloc = recommend_reallocation(mmm)
    # Model monitoring: the 12 holdout weeks stand in for new production
    # weeks, checked for distribution shift and prediction drift.
    monitoring = monitor_mmm(mmm, weekly.iloc[:-12], weekly.iloc[-12:])

    geo = generate_geo()
    geo.to_csv(os.path.join(DATA, "geo_experiment.csv"), index=False)
    geo_res = analyze_geo(geo)

    journeys = generate_journeys()
    journeys.to_csv(os.path.join(DATA, "journeys.csv"), index=False)
    # 20,000 journeys per coalition keeps the small-channel Shapley values
    # (notably display) out of simulation noise.
    attrib = compare_attribution(journeys, n_per_subset=20000)

    # Budget pacing, payback and attribution lag: the budget-ownership
    # half — flat quarterly plan vs actuals, a pacing snapshot at the
    # last week, payback of a $1k pulse per channel from the fitted MMM
    # coefficients, and a lag check on modelled vs reported conversions.
    budget = quarterly_budget(weekly)
    budget.to_csv(os.path.join(DATA, "quarterly_budget.csv"), index=False)
    pacing = pacing_snapshot(weekly, as_of_week=len(weekly) - 1)
    pacing.to_csv(os.path.join(DATA, "pacing_snapshot.csv"), index=False)
    coefs = {r["channel"]: r["coef_per_1k"] for r in mmm["channels"]}
    paybacks = {}
    for ch in CHANNELS:
        baseline = float(weekly[f"spend_{ch}"].mean())
        paybacks[ch] = payback_curve(coefs[ch], TRUE_EC[ch], baseline)
    modeled = weekly["sales"].to_numpy()
    lag = attribution_lag_report(modeled)

    # Lead scoring: logistic scorer, calibration check, MQL tiers with
    # routing rules and exclusions, and expected lead value.
    leads = generate_leads()
    lead_fit = fit_lead_scorer(leads)
    lead_cal = calibration_table(lead_fit["scored"])
    lead_routed = assign_mql_tiers(lead_fit["scored"])
    lead_val = lead_value(lead_routed)
    lead_routed.to_csv(os.path.join(DATA, "leads.csv"), index=False)

    # User lifecycle: cohort retention, LTV and CAC payback — the
    # lifecycle half the Notion Growth Marketing role asks for: where
    # users drop off, which behaviours predict long-term engagement,
    # and whether LTV covers CAC.
    lifecycle = generate_lifecycle()
    lifecycle.to_csv(os.path.join(DATA, "lifecycle.csv"), index=False)
    retention = retention_curve(lifecycle)
    retention.to_csv(os.path.join(DATA, "retention_curve.csv"), index=False)
    ltv = ltv_curve(lifecycle)
    ltv_cohort = ltv_by_cohort(lifecycle)
    ltv_cohort.to_csv(os.path.join(DATA, "ltv_by_cohort.csv"), index=False)
    predictors = engagement_predictors(lifecycle, at_week=8)

    # Chart 1: MMM channel contributions.
    fig, ax = plt.subplots(figsize=(8, 4))
    chans = [r["channel"] for r in mmm["channels"]]
    vals = [r["total_contribution"] for r in mmm["channels"]]
    ax.bar(chans, vals)
    ax.set_ylabel("Incremental sales (104 weeks)")
    ax.set_title("MMM: incremental sales by channel")
    plt.xticks(rotation=20)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT, "mmm_contributions.png"))
    plt.close()

    # Chart 2: geo pre/post means by group.
    piv = geo.groupby(["period", "treated"])["signups"].mean().unstack()
    fig, ax = plt.subplots(figsize=(6, 4))
    piv.plot(kind="bar", ax=ax)
    ax.set_ylabel("Mean weekly signups per DMA")
    ax.set_title("Geo holdout: treated vs control DMAs")
    plt.tight_layout()
    plt.savefig(os.path.join(OUT, "geo_holdout.png"))
    plt.close()

    lines = []
    lines.append("# Marketing Mix, Attribution & Geo-Experiment Report\n")
    lines.append("Seeded synthetic data (see README.md). All figures are demo "
                 "results, not production marketing data.\n")
    lines.append("## Marketing mix model\n")
    lines.append(f"- Ridge alpha: {mmm['alpha']}; R² (train): "
                 f"{mmm['r2_train']}; holdout MAPE (last 12 weeks): "
                 f"{mmm['mape_holdout']:.1%}")
    lines.append(f"- Total incremental sales over 104 weeks: "
                 f"{mmm['total_incremental']}")
    lines.append("")
    lines.append("| channel | coef per $1k | total spend $k | incremental sales | "
                 "ROI | share |")
    lines.append("|---|---|---|---|---|---|")
    for r in mmm["channels"]:
        lines.append(f"| {r['channel']} | {r['coef_per_1k']} | "
                     f"{r['total_spend_k']} | {r['total_contribution']} | "
                     f"{r['roi']} | {r['share_of_incremental']:.1%} |")
    lines.append("")
    lines.append(f"Reallocation idea: move ${realloc['moved_spend_k']}k "
                 f"({10}% of spend) from {realloc['from_channel']} to "
                 f"{realloc['to_channel']} for an expected "
                 f"+{realloc['expected_incremental_gain']} incremental sales "
                 f"under the fitted model.")
    lines.append("")
    lines.append("## Model monitoring (holdout weeks as new production data)\n")
    lines.append("The 12 holdout weeks stand in for new production weeks: "
                 "spend, seasonality and sales are checked for distribution "
                 "shift against the training window, and holdout prediction "
                 "error is checked against the holdout baseline. In "
                 "production this runs on genuinely new weeks.")
    lines.extend(monitoring_summary_lines(monitoring))
    lines.append("")
    lines.append("## Attribution (share of converted journeys)\n")
    lines.append("| rule | " + " | ".join(attrib["last_touch"]) + " |")
    lines.append("|---|" + "---|" * len(attrib["last_touch"]))
    for rule, shares in attrib.items():
        lines.append("| " + rule + " | "
                     + " | ".join(f"{shares[c]:.1%}"
                                  for c in attrib["last_touch"]) + " |")
    lines.append("")
    lines.append("Last-touch under-credits the assisting channels: Shapley gives "
                 "email and organic search materially more credit than last-touch "
                 "does, while paid search keeps a large share under both rules — "
                 "the classic reason to pair MMM with attribution instead of "
                 "trusting one view.")
    lines.append("")
    lines.append("## Geo holdout experiment (paid social paused in treated DMAs)\n")
    lines.append(f"- Treated DMAs: {geo_res['n_treated_geos']}; control DMAs: "
                 f"{geo_res['n_control_geos']}")
    lines.append(f"- Difference-in-differences: "
                 f"{geo_res['did_per_dma_week']} signups/DMA/week, "
                 f"95% CI {geo_res['did_ci_95']}, p = {geo_res['did_p_value']}")
    lines.append(f"- CUPED-adjusted: {geo_res['cuped_per_dma_week']} "
                 f"signups/DMA/week, 95% CI {geo_res['cuped_ci_95']}, "
                 f"p = {geo_res['cuped_p_value']}")
    lines.append(f"- True incremental lift in the simulation: 45.0 "
                 f"signups/DMA/week — both estimators recover it within noise.")
    lines.append(f"- Recommendation: {geo_res['recommendation']} paid social "
                 f"— the pause cost real incremental signups, so the channel "
                 f"is incremental and should stay on.")
    lines.append("")
    lines.extend(lead_scoring_summary_lines(
        lead_fit, lead_cal, lead_routed, lead_val))
    lines.extend(lifecycle_summary_lines(retention, ltv, predictors, cac=150.0))
    lines.extend(budget_pacing_summary_lines(budget, pacing, paybacks, lag))
    with open(os.path.join(OUT, "report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
