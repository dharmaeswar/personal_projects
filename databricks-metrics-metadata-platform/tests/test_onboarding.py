import pytest

from db_platform.onboarding import GOLDEN_PATH_STEPS, GoldenPath, starter_pipeline


def test_initial_readiness_zero():
    assert GoldenPath("Team A").readiness() == 0.0


def test_next_step_first():
    assert GoldenPath("Team A").next_step() == "workspace_access"


def test_complete_steps_and_readiness():
    g = GoldenPath("Team A")
    g.complete("workspace_access")
    g.complete("catalog_grants")
    assert g.readiness() == 0.4
    assert g.next_step() == "cluster_policy"


def test_fully_onboarded():
    g = GoldenPath("Team A")
    for step in GOLDEN_PATH_STEPS:
        g.complete(step)
    assert g.readiness() == 1.0
    assert g.next_step() is None
    assert g.missing() == []


def test_unknown_step_rejected():
    with pytest.raises(ValueError):
        GoldenPath("Team A").complete("free_for_all")


def test_report():
    g = GoldenPath("Team A")
    g.complete("workspace_access")
    report = g.report()
    assert report["team"] == "Team A"
    assert report["readiness"] == 0.2
    assert report["next_step"] == "catalog_grants"
    assert "workspace_access" in report["done"]


def test_starter_pipeline_dag_shape():
    pipe = starter_pipeline("Growth Analytics", "bronze.events", "gold.daily_revenue")
    assert pipe["dag_id"] == "golden_path_growth_analytics"
    assert pipe["schedule"] == "daily"
    task_ids = [t["task_id"] for t in pipe["tasks"]]
    assert task_ids == ["ingest", "validate", "silver", "publish_metrics"]
    validate = pipe["tasks"][1]
    assert validate["depends_on"] == ["ingest"]
