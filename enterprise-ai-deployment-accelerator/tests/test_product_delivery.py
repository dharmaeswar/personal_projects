"""Tests for Applied AI product delivery (prototype to production)."""

import pytest

from enterprise_ai_deployment.product_delivery import (
    DEFINITION_OF_DONE,
    AIFeature,
    missing_done_items,
    promote,
    promotion_decision,
    seeded_benefits_backlog,
    sprint_report,
)

COMPLETE = {item: True for item in DEFINITION_OF_DONE}


def _ready(**overrides):
    args = dict(name="Benefits assistant", stakeholder="HR operations",
                estimate_points=8, stage="pilot", done=dict(COMPLETE),
                prototype_pass_rate=0.92)
    args.update(overrides)
    return AIFeature(**args)


def test_complete_pilot_promotes_to_production():
    feature = _ready()
    decision = promote(feature)
    assert decision["promote"] is True
    assert decision["blockers"] == []
    assert feature.stage == "production"


def test_missing_done_items_block_promotion_by_name():
    done = dict(COMPLETE, code_review_approved=False,
                ci_pipeline_green=False)
    feature = _ready(done=done)
    decision = promotion_decision(feature)
    assert decision["promote"] is False
    assert "definition of done: code_review_approved" in decision["blockers"]
    assert "definition of done: ci_pipeline_green" in decision["blockers"]
    assert feature.stage == "pilot"


def test_weak_prototype_evidence_blocks_even_when_done():
    decision = promotion_decision(_ready(prototype_pass_rate=0.61))
    assert decision["promote"] is False
    assert any("pass rate" in b for b in decision["blockers"])


def test_open_impediment_blocks_promotion():
    feature = _ready(impediments=["UX review slot pending"])
    decision = promotion_decision(feature)
    assert decision["promote"] is False
    assert "impediment: UX review slot pending" in decision["blockers"]


def test_idea_stage_cannot_promote():
    decision = promotion_decision(_ready(stage="idea"))
    assert decision["promote"] is False
    assert any("stage is idea" in b for b in decision["blockers"])


def test_missing_done_items_follow_checklist_order():
    feature = _ready(done={"unit_tests_passing": True})
    missing = missing_done_items(feature)
    assert missing[0] == "business_requirements_confirmed"
    assert "unit_tests_passing" not in missing
    assert len(missing) == len(DEFINITION_OF_DONE) - 1


def test_invalid_estimate_and_unknown_done_item_rejected():
    with pytest.raises(ValueError):
        _ready(estimate_points=4)
    with pytest.raises(ValueError):
        _ready(done={"shipped_on_friday": True})


def test_seeded_backlog_sprint_report():
    report = sprint_report(seeded_benefits_backlog())
    assert report["features"] == 4
    assert report["total_estimate_points"] == 29
    assert report["by_stage"]["pilot"] == 1
    assert report["by_stage"]["prototype"] == 2
    assert report["ready_for_production"] == ["Benefits question assistant"]
    assert "Enrollment guidance prototype" in report["blocked"]
    assert "Claim status explainer" in report["blocked"]
    assert report["open_impediments"] == 1
