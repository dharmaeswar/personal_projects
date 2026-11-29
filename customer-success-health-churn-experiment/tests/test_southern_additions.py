"""Tests for the Southern Company additions: medallion pipeline, dashboard, narrative."""
import json

import pytest

from customer_success import data, health, propensity, kpis
from customer_success import databricks_pipeline, narrative, dashboard
from customer_success.next_best_action import next_best_actions


@pytest.fixture(scope="module")
def customers():
    return data.generate()


@pytest.fixture(scope="module")
def pipe(customers):
    return databricks_pipeline.run_pipeline(customers)


def test_bronze_keeps_seeded_data_clean(pipe):
    assert pipe["bronze_in"] == 2400
    assert pipe["bronze_clean"] == 2400
    assert pipe["bronze_rejected"] == 0
    assert pipe["silver_n"] == 2400


def test_bronze_rejects_bad_rows_with_reasons(customers):
    bad = dict(customers[0])
    bad["nps"] = 99
    bad2 = dict(customers[1])
    del bad2["tickets_90d"]
    clean, rejected = databricks_pipeline.validate_bronze(
        [bad, bad2, customers[2]])
    assert len(clean) == 1 and len(rejected) == 2
    assert "nps out of range" in rejected[0]["reason"]
    assert "missing fields" in rejected[1]["reason"]


def test_silver_derived_features(customers):
    clean, _ = databricks_pipeline.validate_bronze(customers)
    silver = databricks_pipeline.build_silver(clean)
    for row in silver:
        assert row["adoption_rate"] == round(row["features_adopted"] / 8, 3)
        assert row["usage_lift"] == round(row["usage_post"] - row["usage_pre"], 4)
        assert row["health_band"] in ("Healthy", "Watch", "At-Risk")
        assert 0 <= row["adoption_rate"] <= 1


def test_gold_health_mix_sums_to_all(pipe):
    mix = pipe["gold_tables"]["health_mix"]
    assert sum(r["customers"] for r in mix) == 2400
    assert abs(sum(r["share"] for r in mix) - 1.0) < 0.01
    by_band = {r["health_band"]: r["retention_rate"] for r in mix}
    assert by_band["Healthy"] > by_band["At-Risk"]


def test_gold_program_performance_matches_experiments(pipe):
    programs = {r["program"]: r
                for r in pipe["gold_tables"]["program_performance"]}
    onboarding = programs["guided onboarding (randomized)"]
    assert onboarding["retention_lift_pp"] > 0  # planted onboarding effect
    assert (onboarding["treated_median_time_to_value_days"]
            < onboarding["control_median_time_to_value_days"])
    coverage = programs["coverage investment (non-randomized rollout)"]
    assert coverage["retention_lift_pp"] > 0
    assert coverage["mean_usage_lift"] > 0  # planted +0.08 lift


def test_gold_satisfaction_tracks_health(pipe):
    sat = {r["health_band"]: r
           for r in pipe["gold_tables"]["satisfaction_by_band"]}
    assert sat["Healthy"]["mean_nps"] > sat["At-Risk"]["mean_nps"]
    assert sat["Healthy"]["mean_tickets_90d"] < sat["At-Risk"]["mean_tickets_90d"]


def test_gold_churn_features_match_model_inputs(customers, pipe):
    rows, labels = data.features_matrix(customers, "retained")
    features = pipe["gold_tables"]["churn_features"]
    assert len(features) == 2400
    assert features[0]["churned"] == 1 - labels[0]
    assert features[0]["months_on_platform"] == rows[0][0]


def test_spark_helper_is_honest_without_pyspark():
    if databricks_pipeline.spark_available():
        pytest.skip("PySpark is installed here")
    with pytest.raises(ImportError, match="PySpark is not installed"):
        databricks_pipeline.to_spark([{"a": 1}], spark=None)


def test_gold_csvs_written(pipe, tmp_path):
    paths = databricks_pipeline.write_gold_csvs(pipe["gold_tables"], str(tmp_path))
    assert set(paths) == {"health_mix", "program_performance",
                          "satisfaction_by_band", "churn_features"}
    for path in paths.values():
        assert open(path).readline().strip()  # header present


def _results(customers, pipe):
    scored = health.score_all(customers)
    rows, churn_labels = data.features_matrix(customers, "retained")
    churn_labels = [1 - y for y in churn_labels]
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, churn_labels)
    model = propensity.train_logistic(tr_rows, tr_y)
    churn_result = propensity.evaluate(model, te_rows, te_y)
    churn_p = propensity.predict_proba(model, rows)
    _, expand_labels = data.features_matrix(customers, "expanded")
    tr_rows, tr_y, te_rows, te_y = propensity.train_test_split(rows, expand_labels)
    expand_model = propensity.train_logistic(tr_rows, tr_y)
    expand_result = propensity.evaluate(expand_model, te_rows, te_y)
    expand_p = propensity.predict_proba(expand_model, rows)
    action_counts = {}
    for c, cp, ep in zip(scored, churn_p, expand_p):
        top = next_best_actions(c, cp, ep)[0][0]  # action name, not (name, score, reason)
        action_counts[top] = action_counts.get(top, 0) + 1
    return {
        "kpis": kpis.compute_kpis(customers),
        "health_mix": health.health_mix(scored),
        "retention_by_band": health.retention_by_band(scored),
        "churn": churn_result,
        "expansion": expand_result,
        "program_performance": pipe["gold_tables"]["program_performance"],
        "satisfaction_by_band": pipe["gold_tables"]["satisfaction_by_band"],
        "next_best_action_counts": action_counts,
    }


def test_action_counts_are_plain_names_summing_to_all(customers, pipe):
    results = _results(customers, pipe)
    counts = results["next_best_action_counts"]
    assert all(isinstance(k, str) for k in counts)
    assert sum(counts.values()) == 2400
    assert counts["save_offer"] > 0 and counts["expansion_consult"] > 0


def test_narrative_is_deterministic_and_traces_to_numbers(customers, pipe):
    results = _results(customers, pipe)
    first = narrative.narrative_lines(results)
    second = narrative.narrative_lines(results)
    assert first == second and len(first) >= 5
    joined = " ".join(first)
    assert f"{results['churn']['auc']:.3f}" in joined  # AUC quoted exactly
    assert str(results["kpis"]["n"]) in joined  # customer count quoted exactly


def test_findings_json_round_trips(customers, pipe):
    results = _results(customers, pipe)
    payload = json.loads(narrative.findings_json(results))
    assert payload["kpis"]["retention_rate"] == results["kpis"]["retention_rate"]
    assert payload["churn_model"]["auc"] == results["churn"]["auc"]


def test_dashboard_writes_self_contained_html(customers, pipe, tmp_path):
    results = _results(customers, pipe)
    path = dashboard.build_dashboard(results, str(tmp_path / "dashboard.html"))
    text = open(path).read()
    assert "Customer Success" in text
    assert str(results["kpis"]["n"]) in text  # customer count appears
    assert "http" not in text.replace("http-equiv", "")  # no external assets
