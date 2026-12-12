import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from credit_review_bi.bd_analytics import (
    METRIC_REGISTRY, UserStory, build_bd_dataset, build_bd_report,
    compute_kpis, format_bd_report, okr_scorecard, profile_and_quarantine,
    profile_report, reconcile_sql, validate_user_stories,
)


def test_dataset_deterministic_and_sized():
    a, b = build_bd_dataset(), build_bd_dataset()
    assert len(a) == 124
    assert [(p.prospect_id, p.stage) for p in a] == \
           [(p.prospect_id, p.stage) for p in b]


def test_all_four_planted_defects_quarantined_with_reasons():
    valid, quarantined = profile_and_quarantine(build_bd_dataset())
    assert len(valid) == 120
    reasons = {r for _, r in quarantined}
    assert reasons == {"duplicate prospect_id", "negative AUM",
                       "invalid stage: UnknownStage", "missing data owner"}


def test_quarantined_rows_never_enter_kpis():
    prospects = build_bd_dataset()
    valid, quarantined = profile_and_quarantine(prospects)
    kpis = compute_kpis(valid, profile_report(prospects, valid, quarantined))
    assert kpis["partnered_aum_usd_m"] > 0  # -250 defect excluded
    assert kpis["data_fitness_pct"] == round(100 * 120 / 124, 2)


def test_profile_fitness_by_source():
    prospects = build_bd_dataset()
    valid, quarantined = profile_and_quarantine(prospects)
    profile = profile_report(prospects, valid, quarantined)
    assert profile["total_rows"] == 124
    assert sum(s["rows"] for s in profile["by_source"].values()) == 124
    assert all(0 < s["fitness_pct"] <= 100
               for s in profile["by_source"].values())


def test_metric_registry_complete():
    assert len(METRIC_REGISTRY) == 5
    for m in METRIC_REGISTRY:
        assert m.business_definition and m.source_system
        assert m.owner and m.refresh and m.acceptance_criteria


def test_okr_scorecard_progress_and_status():
    kpis = {"partnered_teams": 15.0, "pipeline_conversion_pct": 10.5,
            "analyst_pipeline_total": 100.0, "data_fitness_pct": 96.77,
            "partnered_aum_usd_m": 0.0}
    rows = {r["metric"]: r for r in okr_scorecard(kpis)}
    assert rows["partnered_teams"]["progress_pct"] == 100.0
    assert rows["partnered_teams"]["status"] == "on_track"
    assert rows["pipeline_conversion_pct"]["status"] == "at_risk"
    assert rows["analyst_pipeline_total"]["status"] == "missed"


def test_sql_reconciles_with_python():
    report = build_bd_report()
    assert report["reconciliation"]["mismatches"] == []
    funnel = report["reconciliation"]["results"]["stage_funnel"]
    assert sum(r[1] for r in funnel) == 120


def test_user_story_validation():
    result = validate_user_stories()
    assert result["stories"] == 3
    assert result["uat_passed"] == 2 and result["uat_pending"] == 1
    assert result["problems"] == []
    bad = [UserStory("X", "", "w", "s", [], "unknown")]
    assert len(validate_user_stories(bad)["problems"]) == 3


def test_report_format_mentions_scorecard_and_quarantine():
    text = format_bd_report(build_bd_report())
    assert "OKR/KPI Scorecard" in text
    assert "quarantined BD-9001: negative AUM" in text
    assert "synthetic" in text
