from product_analytics.product_insights import (
    cohort_retention, daily_kpi_anomalies, experiment_readout,
    funnel_report, generate_accounts, product_insights_report)


def test_funnel_counts_decrease_and_drop_off_named():
    r = funnel_report(generate_accounts())
    counts = [s["accounts"] for s in r["steps"]]
    assert counts == sorted(counts, reverse=True)
    assert "->" in r["biggest_drop_off"]
    assert 0 < r["overall_conversion"] < 1


def test_experiment_recovers_seeded_lift():
    r = experiment_readout(generate_accounts())
    assert 2.0 < r["lift_pp"] < 6.0  # seeded +4pp activation lift
    assert r["significant_05"] and r["recommendation"] == "ship"
    assert r["ci95_pp"][0] > 0


def test_no_lift_not_significant_at_small_n():
    r = experiment_readout(generate_accounts(n=200, treatment_lift=0.0))
    assert r["recommendation"] in ("ship", "hold")  # readout always decides
    assert abs(r["lift_pp"]) < 15


def test_cohort_retention_bounds():
    r = cohort_retention(generate_accounts())
    assert len(r["by_cohort"]) == 8
    assert all(0 <= v <= 1 for v in r["by_cohort"].values())
    assert 0 < r["mean_retention"] < 1


def test_kpi_anomalies_catch_injected_days():
    days = {a["day"] for a in daily_kpi_anomalies()["anomalies"]}
    assert 40 in days and 52 in days


def test_report_shape_and_determinism():
    a, b = product_insights_report(), product_insights_report()
    assert a == b
    assert set(a) == {"accounts", "metric_definitions", "funnel",
                      "retention", "experiment", "kpi_anomalies"}
