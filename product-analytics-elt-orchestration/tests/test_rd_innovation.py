from product_analytics.rd_innovation import CATALOG, run_innovation_elt, seed_sources


def test_seed_is_deterministic_with_planted_defects():
    a, b = seed_sources(), seed_sources()
    assert a == b
    assert len(a["material_master"]) == 24
    assert len(a["formulation_trials"]) == 245


def test_quarantine_catches_exactly_the_planted_defects():
    run = run_innovation_elt()
    assert run.staged_trials == 240
    reasons = {q["trial_id"]: q["reason"] for q in run.quarantined}
    assert len(reasons) == 5
    assert "duplicate" in reasons["TR-0000"]
    assert "unknown material" in reasons["TR-9001"]
    assert "invalid lab_result" in reasons["TR-9002"]
    assert "negative cost" in reasons["TR-9003"]
    assert "missing material" in reasons["TR-9004"]


def test_kpi_mart_grain_and_reconciliation():
    run = run_innovation_elt()
    assert [k["category"] for k in run.kpis] == [
        "Home Care", "Oral Care", "Personal Care", "Skin Care"]
    assert sum(k["trials"] for k in run.kpis) == run.staged_trials == 240
    for k in run.kpis:
        assert 0 <= k["pass_rate"] <= 1
        assert k["passed_trials"] <= k["trials"]
        assert k["cost_per_passed_trial_usd"] > 0


def test_all_quality_checks_pass():
    run = run_innovation_elt()
    assert all(c["status"] == "PASS" and c["bad_rows"] == 0
               for c in run.quality)
    assert len(run.quality) == 4


def test_rerun_is_idempotent_and_catalogued():
    first, second = run_innovation_elt(), run_innovation_elt()
    assert first.kpis == second.kpis
    assert "mart_innovation_kpis" in CATALOG
