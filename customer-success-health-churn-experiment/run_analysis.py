"""End-to-end run: KPIs, health mix, propensity models, experiments, next best action.

Usage: python run_analysis.py
Prints every result the README quotes, so the numbers in the README are the
numbers this script actually produced on the seeded synthetic data.
Also runs the Databricks-style medallion pipeline (bronze -> silver -> gold),
writes the gold tables to outputs/, builds the HTML dashboard, and prints
the plain-language insight narratives.
"""
import os

from customer_success import data, health, propensity, experiments, kpis
from customer_success import databricks_pipeline, narrative, dashboard
from customer_success import member_experience, lead_optimization
from customer_success import segmentation
from customer_success.next_best_action import next_best_actions


def main():
    customers = data.generate()
    scored = health.score_all(customers)
    kpis_result = kpis.compute_kpis(customers)
    print("== KPIs ==")
    for key, val in kpis_result.items():
        print(f"  {key}: {val}")
    print("== Health mix ==", health.health_mix(scored))
    print("== Retention by health band ==", health.retention_by_band(scored))

    rows, churn_labels = data.features_matrix(customers, "retained")
    _, expand_labels = data.features_matrix(customers, "expanded")
    churn_labels = [1 - y for y in churn_labels]  # model churn (1 = churned)
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, churn_labels)
    churn_model = propensity.train_logistic(tr_rows, tr_y)
    churn_result = propensity.evaluate(churn_model, te_rows, te_y)
    print("== Churn model (held-out) ==", churn_result)
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, expand_labels)
    expand_model = propensity.train_logistic(tr_rows, tr_y)
    expand_result = propensity.evaluate(expand_model, te_rows, te_y)
    print("== Expansion model (held-out) ==", expand_result)

    print("== Onboarding A/B (randomized) ==")
    treat = [c for c in customers if c["onboard_treat"]]
    control = [c for c in customers if not c["onboard_treat"]]
    print("  SRM:", experiments.srm_chi2(len(treat), len(control)))
    print("  time-to-value:", experiments.welch_ttest(
        [c["time_to_value_days"] for c in treat],
        [c["time_to_value_days"] for c in control]))
    print("  retention:", experiments.welch_ttest(
        [1 if c["retained"] else 0 for c in treat],
        [1 if c["retained"] else 0 for c in control]))
    adj_t, theta = experiments.cuped_adjust(
        [c["usage_post"] for c in treat], [c["usage_pre"] for c in treat],
        theta=experiments.cuped_theta(
            [c["usage_post"] for c in customers], [c["usage_pre"] for c in customers]))
    adj_c, _ = experiments.cuped_adjust(
        [c["usage_post"] for c in control], [c["usage_pre"] for c in control],
        theta=experiments.cuped_theta(
            [c["usage_post"] for c in customers], [c["usage_pre"] for c in customers]))
    print("  CUPED theta (treat arm):", theta)
    print("  CUPED usage_post:", experiments.welch_ttest(adj_t, adj_c))

    print("== Coverage investment (non-randomized rollout) ==")
    cov = [c for c in customers if c["coverage_treat"]]
    nocov = [c for c in customers if not c["coverage_treat"]]
    did = experiments.difference_in_differences(
        [c["usage_pre"] for c in cov], [c["usage_post"] for c in cov],
        [c["usage_pre"] for c in nocov], [c["usage_post"] for c in nocov])
    print("  DiD on usage (planted +0.08):", did)
    series = data.weekly_series(customers)
    sc = experiments.synthetic_control(
        series["treated_pre"], series["donors_pre"],
        series["treated_post"], series["donors_post"])
    print("  Synthetic control (donors:", series["donor_names"], "):", sc)

    print("== Member digital-experience experiment (Oscar addition) ==")
    members = member_experience.generate_members()
    member_result = member_experience.evaluate_member_experiment(members)
    for key, val in member_result.items():
        print(f"  {key}: {val}")

    print("== Lead optimization (Farmers addition) ==")
    leads = lead_optimization.generate_leads()
    lead_scored = lead_optimization.score_leads(leads)
    print("  Conversion model (held-out):", lead_scored["held_out"])
    lead_econ = lead_optimization.channel_economics(leads, lead_scored["probs"])
    for channel, vals in lead_econ.items():
        print(f"  {channel}: {vals['leads']} leads, "
              f"conv {vals['conversion_rate']}, "
              f"CPA ${vals['cost_per_acquisition']}, "
              f"EV/lead ${vals['expected_value_per_lead']}")
    lead_top = lead_optimization.prioritize_leads(leads, lead_scored["probs"])
    print("  Top-300 follow-up list captures",
          f"{lead_top['capture_share']:.1%} of expected conversions, "
          f"expected premium ${lead_top['expected_premium']:,.0f}, "
          f"cost ${lead_top['followup_cost']:,.0f}")

    print("== Customer segmentation (Lowe's addition) ==")
    seg_rows = segmentation.feature_rows(customers)
    seg_assign, _, _, _ = segmentation.kmeans(seg_rows, k=4)
    seg_table = segmentation.segment_summary(customers, seg_assign, k=4)
    for p in seg_table:
        print(f"  {p['name']}: {p['size']} customers ({p['share']:.1%}), "
              f"retention {p['retention_rate']:.1%}, mean NPS {p['mean_nps']}, "
              f"mean logins {p['mean_weekly_logins']}, "
              f"mean tickets {p['mean_tickets_90d']}")
    churn_labels_all = [0 if c["retained"] else 1 for c in customers]
    seg_tree, seg_importance = segmentation.fit_decision_tree(
        seg_rows, churn_labels_all, list(segmentation.SEGMENT_FEATURES), max_depth=3
    )
    print("  Decision-tree churn drivers (importance):", seg_importance)
    driver_features = [f for f in segmentation.SEGMENT_FEATURES if f != "nps"]
    driver_rows = segmentation.feature_rows(customers, driver_features)
    ols = segmentation.fit_ols(
        driver_rows, [c["nps"] for c in customers], driver_features
    )
    print(f"  OLS drivers of NPS (R² {ols['r_squared']}):", ols["drivers_ranked"])

    print("== Next best action (sample) ==")
    churn_p = propensity.predict_proba(churn_model, rows)
    expand_p = propensity.predict_proba(expand_model, rows)
    action_counts = {}
    for c, cp, ep in zip(scored, churn_p, expand_p):
        top = next_best_actions(c, cp, ep)[0][0]  # action name, not (name, score, reason)
        action_counts[top] = action_counts.get(top, 0) + 1
    for c, cp, ep in list(zip(scored, churn_p, expand_p))[:3]:
        print(f"  customer {c['customer_id']} [{c['health_band']}, "
              f"churn_p={cp:.2f}, expand_p={ep:.2f}]:",
              next_best_actions(c, cp, ep)[0])
    print("== Next best action counts ==", action_counts)

    print("== Databricks-style pipeline (bronze -> silver -> gold) ==")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
    pipe = databricks_pipeline.run_pipeline(customers, out_dir=out_dir)
    print(f"  engine: {pipe['engine']} (PySpark installed: "
          f"{databricks_pipeline.spark_available()})")
    print(f"  bronze: {pipe['bronze_clean']} clean, "
          f"{pipe['bronze_rejected']} rejected of {pipe['bronze_in']}")
    print(f"  silver: {pipe['silver_n']} rows")
    print(f"  gold CSVs: {sorted(pipe['gold_csvs'].values())}")

    results = {
        "kpis": kpis_result,
        "health_mix": health.health_mix(scored),
        "retention_by_band": health.retention_by_band(scored),
        "churn": churn_result,
        "expansion": expand_result,
        "program_performance": pipe["gold_tables"]["program_performance"],
        "satisfaction_by_band": pipe["gold_tables"]["satisfaction_by_band"],
        "next_best_action_counts": action_counts,
    }
    dash_path = os.path.join(out_dir, "dashboard.html")
    dashboard.build_dashboard(results, dash_path)
    print(f"== Dashboard == {dash_path}")
    print("== Insight narratives (deterministic, no LLM called) ==")
    for line in narrative.narrative_lines(results):
        print(f"  - {line}")
    with open(os.path.join(out_dir, "findings.json"), "w") as f:
        f.write(narrative.findings_json(results))
    print("== GenAI handoff == outputs/findings.json "
          "(paste into a GenAI assistant with the README prompt)")


if __name__ == "__main__":
    main()
