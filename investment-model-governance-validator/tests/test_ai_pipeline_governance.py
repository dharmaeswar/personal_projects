"""Tests for the AI pipeline-governance checkpoints and tollgates."""

import pytest

from investment_governance import ai_pipeline_governance as pg


def all_evidence():
    return {cid: True for cid in pg.CHECKPOINT_IDS}


def model_a():
    """Fully evidenced: passes every tollgate, compliant on day 9."""
    return pg.ModelVersion(
        "IMG-GOV-A", "1.0", "ds-2026-11",
        lineage=["ds-2026-11"], submitted_day=0, passed_day=9,
        evidence=all_evidence(),
    )


def model_b():
    """One required validation checkpoint failed (robustness stress),
    plus the optional independent sign-off missing."""
    evidence = all_evidence()
    evidence["val-robustness-stress"] = False
    evidence["val-independent-signoff"] = False
    return pg.ModelVersion(
        "IMG-GOV-B", "1.0", "ds-2026-11",
        lineage=["ds-2026-11"], submitted_day=2,
        evidence=evidence,
    )


def model_c():
    """Only the data-stage checkpoints evidenced."""
    evidence = {
        cid: True
        for cid in pg.CHECKPOINT_IDS
        if cid.startswith("data-")
    }
    return pg.ModelVersion(
        "IMG-GOV-C", "1.0", "ds-2026-11",
        lineage=["ds-2026-11", "ds-missing-99"], submitted_day=5,
        evidence=evidence,
    )


# --- Checkpoints ---

def test_missing_evidence_fails_never_passes_by_default():
    model = pg.ModelVersion("IMG-GOV-X", "1.0", "ds-2026-11", evidence={})
    results = model.evaluate_checkpoints()
    assert len(results) == len(pg.CHECKPOINTS) == 14
    assert all(passed is False for passed in results.values())


def test_stage_limited_evaluation_returns_only_that_stage():
    results = model_a().evaluate_checkpoints(stage="validation")
    assert sorted(results) == [
        "val-explainability-artifact",
        "val-fairness-metrics",
        "val-independent-signoff",
        "val-robustness-stress",
    ]
    assert all(results.values())


def test_unknown_stage_or_principle_rejected():
    with pytest.raises(ValueError):
        pg.Checkpoint("x", "launch", "fairness", "bad stage")
    with pytest.raises(ValueError):
        pg.Checkpoint("x", "data", "speed", "bad principle")


# --- Tollgates ---

def test_fully_evidenced_model_passes_every_tollgate():
    model = model_a()
    assert model.fully_governed() is True
    gates = model.evaluate_all_tollgates()
    assert sorted(gates) == sorted(pg.LIFECYCLE_STAGES)
    assert all(g["passed"] for g in gates.values())
    assert all(g["blocking"] == [] for g in gates.values())


def test_one_failed_required_checkpoint_blocks_its_tollgate():
    gate = model_b().evaluate_tollgate("validation")
    assert gate["passed"] is False
    assert gate["blocking"] == ["val-robustness-stress"]
    # The other stages still pass for this model.
    assert model_b().evaluate_tollgate("data")["passed"] is True
    assert model_b().evaluate_tollgate("deployment")["passed"] is True
    assert model_b().fully_governed() is False


def test_optional_checkpoint_failure_does_not_block():
    gate = model_b().evaluate_tollgate("validation")
    assert "val-independent-signoff" in gate["optional_failed"]
    assert "val-independent-signoff" not in gate["blocking"]


def test_partially_evidenced_model_fails_later_tollgates():
    model = model_c()
    assert model.evaluate_tollgate("data")["passed"] is True
    assert model.evaluate_tollgate("training")["passed"] is False
    assert model.evaluate_tollgate("monitoring")["passed"] is False
    assert model.fully_governed() is False


# --- Lineage ---

def test_lineage_ok_when_every_link_resolves():
    known = {"ds-2026-11": True}
    result = model_a().check_lineage(known)
    assert result["lineage_ok"] is True
    assert result["broken_links"] == []


def test_broken_lineage_link_reported_by_id():
    known = {"ds-2026-11": True}
    result = model_c().check_lineage(known)
    assert result["lineage_ok"] is False
    assert result["broken_links"] == ["ds-missing-99"]


# --- KPIs ---

def test_tollgate_kpis_on_seeded_models():
    kpis = pg.tollgate_kpis([model_a(), model_b(), model_c()], as_of_day=20)
    assert kpis["models_tracked"] == 3
    # Only model A passes every tollgate: 1/3.
    assert kpis["pct_passing_tollgates"] == 0.3333
    # Only model A has a compliance day: 9 - 0 = 9 days.
    assert kpis["mean_time_to_compliance_days"] == 9.0
    # Fairness: A 2/2, B 2/2, C 1/2 -> 5/6.
    assert kpis["pass_rate_by_principle"]["fairness"] == 0.8333
    # Transparency: A 2/2, B 2/2, C 0/2 (no training/validation evidence) -> 4/6.
    assert kpis["pass_rate_by_principle"]["transparency"] == 0.6667
    # Accountability: A 6/6, B 5/6, C 2/6 -> 13/18.
    assert kpis["pass_rate_by_principle"]["accountability"] == 0.7222
    # Robustness: A 3/3, B 2/3, C 0/3 -> 5/9.
    assert kpis["pass_rate_by_principle"]["robustness"] == 0.5556
    # Privacy: every model documents provenance -> 3/3.
    assert kpis["pass_rate_by_principle"]["privacy"] == 1.0
    assert kpis["pass_rate_by_stage"]["data"] == 1.0
    assert kpis["pass_rate_by_stage"]["training"] == 0.6667
    assert kpis["pass_rate_by_stage"]["validation"] == 0.5
    assert kpis["pass_rate_by_stage"]["deployment"] == 0.6667
    assert kpis["pass_rate_by_stage"]["monitoring"] == 0.6667
    assert kpis["as_of_day"] == 20


def test_kpis_with_no_models():
    kpis = pg.tollgate_kpis([], as_of_day=1)
    assert kpis["models_tracked"] == 0
    assert kpis["pct_passing_tollgates"] == 0.0
    assert kpis["mean_time_to_compliance_days"] is None
    assert all(v == 0.0 for v in kpis["pass_rate_by_principle"].values())
    assert all(v == 0.0 for v in kpis["pass_rate_by_stage"].values())


def test_kpis_with_no_passing_model_have_no_compliance_time():
    kpis = pg.tollgate_kpis([model_b(), model_c()], as_of_day=20)
    assert kpis["pct_passing_tollgates"] == 0.0
    assert kpis["mean_time_to_compliance_days"] is None
