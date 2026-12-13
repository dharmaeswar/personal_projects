from ml_platform.product_analytics import (STAGES, backlog_priorities,
    friction_by_stage, generate_runs, release_impact, release_readiness)

RUNS = generate_runs()

def test_seeded_deterministic():
    assert generate_runs() == RUNS and len(RUNS) == 36

def test_stages_complete():
    assert all(set(r.stage_minutes) == set(STAGES) for r in RUNS)

def test_friction_ranked():
    rows = friction_by_stage(RUNS)
    scores = [r["median_minutes"] * (1 + r["failure_rate"]) for r in rows]
    assert scores == sorted(scores, reverse=True) and len(rows) == len(STAGES)

def test_post_release_friction_lower_at_target_stages():
    base = {r["stage"]: r["median_minutes"] for r in friction_by_stage(RUNS, "baseline")}
    post = {r["stage"]: r["median_minutes"] for r in friction_by_stage(RUNS, "post_release")}
    assert post["data_access"] < base["data_access"]
    assert post["registry_promotion"] < base["registry_promotion"]

def test_release_impact_improves():
    impact = release_impact(RUNS)
    assert impact["first_run_improvement_pct"] > 0
    assert impact["post_release"]["median_promotion_lead_hours"] < impact["baseline"]["median_promotion_lead_hours"]
    assert 0 <= impact["post_release"]["deployment_success_rate"] <= 1

def test_readiness_gate():
    ok = release_readiness({k: True for k in ("access_reviewed", "reproducible_manifest",
        "governance_approved", "eval_gate_passed", "limitations_documented")})
    assert ok == {"ready": True, "missing": []}
    bad = release_readiness({"access_reviewed": True})
    assert not bad["ready"] and "governance_approved" in bad["missing"]

def test_backlog_priorities_sorted():
    rows = backlog_priorities(friction_by_stage(RUNS), {"training": 5, "data_access": 2})
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)

def test_support_load_reported():
    impact = release_impact(RUNS)
    assert impact["baseline"]["support_tickets"] >= 0
