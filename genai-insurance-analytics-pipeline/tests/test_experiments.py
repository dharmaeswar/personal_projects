"""Tests for the experiments module: A/B, diff-in-diff, ablation."""

from genai_pipeline import experiments


def test_ab_assignment_is_balanced_and_seeded(mart_rows):
    ids = [r["claim_id"] for r in mart_rows]
    first = experiments.assign_ab(ids)
    second = experiments.assign_ab(ids)
    assert first == second  # deterministic
    assert len(first["treatment"]) == len(ids) // 2
    assert len(first["control"]) == len(ids) - len(ids) // 2
    assert sorted(first["treatment"] + first["control"]) == sorted(ids)


def test_ab_recovers_seeded_effect(mart_rows):
    result = experiments.ab_test(mart_rows)
    # Seeded true effect is -6 days; the estimate should be within 4
    # days of it, the CI should exclude 0, and the p-value should be
    # small: the effect is real in the simulation by construction.
    assert abs(result["effect_days"]
               - experiments.TRUE_TREATMENT_EFFECT_DAYS) < 4.0
    assert result["ci_95"]["hi"] < 0
    assert result["p_value"] < 0.05
    assert (result["arms"]["treatment"]
            + result["arms"]["control"]) == len(mart_rows)


def test_bootstrap_ci_contains_effect(mart_rows):
    result = experiments.ab_test(mart_rows)
    lo, hi = result["ci_95"]["lo"], result["ci_95"]["hi"]
    assert lo <= result["effect_days"] <= hi
    assert lo < hi


def test_diff_in_diff_recovers_seeded_lift():
    panel = experiments.kpi_panel()
    result = experiments.diff_in_diff(panel)
    # Seeded lift is 0.05 on top of a 0.01 common trend.
    assert abs(result["did_points"]
               - experiments.TRUE_ROLLOUT_LIFT_POINTS) < 0.02
    assert result["treated_change_points"] > result[
        "control_change_points"]


def test_ablation_full_beats_ablated_variants(mart_rows):
    result = experiments.ablation(mart_rows)
    assert result["full"]["mean_completeness"] == 1.0
    assert result["no_premium"]["mean_completeness"] == 0.75
    assert result["no_duration"]["mean_completeness"] == 0.75
    # Dropping facts never invents numbers: groundedness stays perfect.
    for variant in result.values():
        assert variant["grounded_share"] == 1.0


def test_run_all_and_report(mart_rows):
    results = experiments.run_all(mart_rows)
    assert set(results) == {"ab_test", "kpi_panel", "diff_in_diff",
                            "ablation"}
    text = experiments.render_report(results)
    assert "A/B test" in text
    assert "Diff-in-diff" in text
    assert "ablation" in text
