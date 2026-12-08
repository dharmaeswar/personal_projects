"""Tests for design specs, testability scoring, AI verification, lifecycle, gates."""

import pytest

from feature_delivery import (
    DesignSpec,
    Feature,
    GeneratedChange,
    ReleaseGate,
    TestPlan,
)
from run_demo import build_blocked, build_shippable


def sound_design(**overrides):
    kwargs = dict(
        feature_id="F-1",
        title="Quote totals",
        requirements=["show totals"],
        acceptance_criteria={"show totals": ["total is units times price"]},
        architecture_notes="Stays in the billing service layer.",
        effort_days=5,
    )
    kwargs.update(overrides)
    return DesignSpec(**kwargs)


def sound_plan(**overrides):
    kwargs = dict(
        feature_id="F-1",
        coverage={"unit": 0.9, "integration": 0.7, "e2e": 0.4},
        determinism={
            "no wall-clock reads": True,
            "no unseeded randomness": True,
            "no live network": True,
        },
        dependencies_mocked=["billing-api"],
        external_dependencies=["billing-api"],
    )
    kwargs.update(overrides)
    return TestPlan(**kwargs)


def sound_change(**overrides):
    kwargs = dict(
        change_id="C-1",
        model="assistant-v2",
        prompt_hash="a1b2c3",
        license="MIT",
        files={"billing/pricing.py": "def total(u, p):\n    return u * p\n"},
        tests_passed=True,
        test_coverage=0.9,
        target_layer="billing-service",
        allowed_layers=["billing-service", "api"],
    )
    kwargs.update(overrides)
    return GeneratedChange(**kwargs)


# --- design specs ---


def test_design_validates_clean():
    assert sound_design().validate() == []


def test_design_flags_untraced_requirement():
    findings = sound_design(requirements=["show totals", "audit log"]).validate()
    assert any("audit log" in f for f in findings)


def test_design_flags_orphan_criteria():
    spec = sound_design(
        acceptance_criteria={
            "show totals": ["total is units times price"],
            "unknown req": ["something"],
        }
    )
    assert any("unknown req" in f for f in spec.validate())


def test_design_flags_missing_architecture_and_estimate():
    findings = sound_design(architecture_notes="", effort_days=None).validate()
    assert any("architecture" in f for f in findings)
    assert any("effort" in f for f in findings)


def test_design_approve_requires_clean_spec():
    spec = sound_design(requirements=[])
    with pytest.raises(ValueError, match="cannot approve"):
        spec.approve("reviewer")


def test_design_approve_records_reviewer():
    spec = sound_design()
    spec.approve("reviewer-a")
    assert spec.approved and spec.reviewer == "reviewer-a"


def test_design_coverage_partial():
    spec = sound_design(requirements=["a", "b", "c"])
    spec.acceptance_criteria = {"a": ["x"], "b": ["y"]}
    assert spec.coverage() == pytest.approx(2 / 3)


def test_design_coverage_empty_is_zero():
    assert sound_design(requirements=[]).coverage() == 0.0


# --- testability ---


def test_plan_clean_has_no_findings_and_full_score():
    plan = sound_plan()
    assert plan.findings() == []
    assert plan.score() == 100


def test_plan_flags_low_unit_coverage():
    plan = sound_plan(coverage={"unit": 0.5, "integration": 0.7, "e2e": 0.4})
    assert any("unit coverage" in f for f in plan.findings())
    assert plan.score() < 100


def test_plan_flags_nondeterminism():
    plan = sound_plan(determinism={"no wall-clock reads": False})
    assert any("wall-clock" in f for f in plan.findings())


def test_plan_flags_unmocked_dependency():
    plan = sound_plan(dependencies_mocked=[])
    assert any("billing-api" in f for f in plan.findings())


def test_plan_score_counts_each_layer():
    plan = sound_plan(coverage={"unit": 0.9, "integration": 0.7, "e2e": 0.1})
    assert 0 < plan.score() < 100


# --- AI-generated code verification ---


def test_change_clean_verifies():
    assert sound_change().verify() == []
    assert sound_change().is_clean()


def test_change_flags_missing_provenance():
    change = sound_change(model="", prompt_hash="")
    assert any("provenance" in f for f in change.verify())


def test_change_flags_unlisted_license():
    change = sound_change(license="GPL-3.0")
    assert any("license" in f for f in change.verify())


def test_change_flags_failed_tests_and_low_coverage():
    change = sound_change(tests_passed=False, test_coverage=0.4)
    findings = change.verify()
    assert any("tests did not pass" in f for f in findings)
    assert any("test adequacy" in f for f in findings)


def test_change_flags_unsafe_call_and_secret():
    source = "api_key = 'sk-live-12345678'\nimport os\nos.system('rm -rf /tmp/x')\n"
    change = sound_change(files={"app.py": source})
    findings = change.verify()
    assert any("unsafe call" in f for f in findings)
    assert any("secret" in f for f in findings)


def test_change_flags_aws_key_pattern():
    change = sound_change(files={"app.py": "key = 'AKIAIOSFODNN7EXAMPLE'\n"})
    assert any("secret" in f for f in change.verify())


def test_change_flags_oversized_file():
    source = "\n".join(f"# line {i}" for i in range(501))
    change = sound_change(files={"big.py": source})
    assert any("maintainability" in f for f in change.verify())


def test_change_flags_wrong_layer():
    change = sound_change(target_layer="batch")
    assert any("architectural fit" in f for f in change.verify())


# --- lifecycle ---


def test_feature_advances_in_order():
    feature = Feature(feature_id="F-1", title="T")
    feature.advance("design")
    feature.advance("build")
    assert feature.stage == "build"
    assert feature.history == ["draft -> design", "design -> build"]


def test_feature_rejects_skipped_stage():
    feature = Feature(feature_id="F-1", title="T")
    with pytest.raises(ValueError, match="cannot move"):
        feature.advance("test")


def test_feature_rejects_unknown_stage():
    feature = Feature(feature_id="F-1", title="T")
    with pytest.raises(ValueError, match="unknown stage"):
        feature.advance("deploy")


def test_feature_can_return_to_design_from_build():
    feature = Feature(feature_id="F-1", title="T")
    feature.advance("design")
    feature.advance("build")
    feature.advance("design")
    assert feature.stage == "design"


def test_estimate_variance():
    feature = Feature(feature_id="F-1", title="T", effort_days=5, actual_days=6)
    assert feature.estimate_variance() == pytest.approx(0.2)


def test_estimate_variance_needs_both_numbers():
    assert Feature(feature_id="F-1", title="T", effort_days=5).estimate_variance() is None


# --- release gates ---


def sound_gate(**overrides):
    design = sound_design()
    design.approve("reviewer-a")
    kwargs = dict(
        feature_id="F-1",
        design=design,
        test_plan=sound_plan(),
        generated_changes=[sound_change()],
        docs_complete=True,
        approvals=["reviewer-a"],
    )
    kwargs.update(overrides)
    return ReleaseGate(**kwargs)


def test_gate_allows_clean_feature():
    verdict, reasons = sound_gate().verdict()
    assert verdict == "ALLOW"
    assert reasons == []


def test_gate_blocks_unapproved_design():
    design = sound_design()
    verdict, reasons = sound_gate(design=design).verdict()
    assert verdict == "BLOCK"
    assert any("not approved" in r for r in reasons)


def test_gate_blocks_bad_ai_change():
    verdict, reasons = sound_gate(
        generated_changes=[sound_change(license="GPL-3.0")]
    ).verdict()
    assert verdict == "BLOCK"
    assert any("license" in r for r in reasons)


def test_gate_blocks_missing_docs_and_approvals():
    verdict, reasons = sound_gate(docs_complete=False, approvals=[]).verdict()
    assert verdict == "BLOCK"
    assert any("documentation" in r for r in reasons)
    assert any("approvals" in r for r in reasons)


def test_demo_shippable_feature_allows():
    verdict, reasons = build_shippable().verdict()
    assert verdict == "ALLOW"
    assert reasons == []


def test_demo_blocked_feature_blocks_with_reasons():
    verdict, reasons = build_blocked().verdict()
    assert verdict == "BLOCK"
    assert len(reasons) >= 5
    assert any("architecture" in r for r in reasons)
    assert any("ai-generated code" in r for r in reasons)
