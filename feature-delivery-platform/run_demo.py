"""Demo: two features through the delivery platform — one ships, one blocks."""

from feature_delivery import (
    DesignSpec,
    Feature,
    GeneratedChange,
    ReleaseGate,
    TestPlan,
)

CLEAN_SOURCE = '''def price_quote(units, unit_price):
    """Return the total price for a quote line."""
    if units < 0 or unit_price < 0:
        raise ValueError("units and price must be non-negative")
    return round(units * unit_price, 2)
'''


def build_shippable() -> ReleaseGate:
    design = DesignSpec(
        feature_id="F-101",
        title="Quote totals on the billing summary",
        requirements=["show line totals", "reject negative inputs"],
        acceptance_criteria={
            "show line totals": ["total equals units times price, rounded to cents"],
            "reject negative inputs": ["negative units raise ValueError"],
        },
        architecture_notes="Pricing stays in the billing service layer; no new data store.",
        effort_days=5,
    )
    design.approve("senior-reviewer")
    plan = TestPlan(
        feature_id="F-101",
        coverage={"unit": 0.92, "integration": 0.71, "e2e": 0.40},
        determinism={
            "no wall-clock reads": True,
            "no unseeded randomness": True,
            "no live network": True,
        },
        dependencies_mocked=["billing-api"],
        external_dependencies=["billing-api"],
    )
    change = GeneratedChange(
        change_id="C-1",
        model="assistant-v2",
        prompt_hash="a1b2c3",
        license="proprietary",
        files={"billing/pricing.py": CLEAN_SOURCE},
        tests_passed=True,
        test_coverage=0.92,
        target_layer="billing-service",
        allowed_layers=["billing-service", "api"],
    )
    return ReleaseGate(
        feature_id="F-101",
        design=design,
        test_plan=plan,
        generated_changes=[change],
        docs_complete=True,
        approvals=["senior-reviewer"],
    )


def build_blocked() -> ReleaseGate:
    design = DesignSpec(
        feature_id="F-102",
        title="Bulk invoice export",
        requirements=["export 10k invoices", "email the file"],
        acceptance_criteria={"export 10k invoices": ["file downloads in under 60s"]},
        architecture_notes="",
        effort_days=8,
    )
    plan = TestPlan(
        feature_id="F-102",
        coverage={"unit": 0.55, "integration": 0.40, "e2e": 0.10},
        determinism={
            "no wall-clock reads": False,
            "no unseeded randomness": True,
            "no live network": False,
        },
        dependencies_mocked=[],
        external_dependencies=["mail-service"],
    )
    change = GeneratedChange(
        change_id="C-2",
        model="",
        prompt_hash="",
        license="GPL-3.0",
        files={"export/run.py": "import os\nos.system('zip invoices.zip *.csv')\n"},
        tests_passed=False,
        test_coverage=0.40,
        target_layer="batch",
        allowed_layers=["api"],
    )
    return ReleaseGate(
        feature_id="F-102",
        design=design,
        test_plan=plan,
        generated_changes=[change],
        docs_complete=False,
        approvals=[],
    )


def main() -> None:
    for gate in (build_shippable(), build_blocked()):
        feature = Feature(feature_id=gate.feature_id, title=gate.design.title)
        for stage in ("design", "build", "test", "review"):
            feature.advance(stage)
        verdict, reasons = gate.verdict()
        print(f"{gate.feature_id} {gate.design.title}")
        print(f"  stage: {feature.stage}")
        print(f"  design coverage: {gate.design.coverage():.0%}")
        print(f"  testability score: {gate.test_plan.score()}/100")
        print(f"  release verdict: {verdict}")
        for reason in reasons:
            print(f"    - {reason}")


if __name__ == "__main__":
    main()
