from mfe.quality import QualityGate


def _clean():
    return QualityGate().evaluate(
        type_errors=0,
        coverage_pct=85.0,
        a11y_violations=[],
        bundle_within_budget=True,
    )


def test_clean_build_passes_all_gates():
    report = _clean()
    assert report.passed is True
    assert report.blocking == []
    assert all(g["passed"] for g in report.gates.values())


def test_type_errors_block():
    report = QualityGate().evaluate(
        type_errors=3, coverage_pct=85.0, a11y_violations=[], bundle_within_budget=True
    )
    assert report.passed is False
    assert "3 type errors" in report.blocking


def test_low_coverage_blocks():
    report = QualityGate().evaluate(
        type_errors=0, coverage_pct=62.0, a11y_violations=[], bundle_within_budget=True
    )
    assert report.passed is False
    assert any("below floor" in b for b in report.blocking)


def test_a11y_violations_block():
    report = QualityGate().evaluate(
        type_errors=0,
        coverage_pct=85.0,
        a11y_violations=["icon-only button needs an aria-label"],
        bundle_within_budget=True,
    )
    assert report.passed is False
    assert "icon-only button needs an aria-label" in report.blocking


def test_over_budget_bundle_blocks():
    report = QualityGate().evaluate(
        type_errors=0, coverage_pct=85.0, a11y_violations=[], bundle_within_budget=False
    )
    assert report.passed is False
    assert "bundle over budget" in report.blocking


def test_unrun_check_counts_as_failed():
    report = QualityGate().evaluate(
        type_errors=None, coverage_pct=None, a11y_violations=None,
        bundle_within_budget=None,
    )
    assert report.passed is False
    assert len(report.blocking) == 4


def test_coverage_floor_is_configurable():
    gate = QualityGate(coverage_floor=90)
    report = gate.evaluate(
        type_errors=0, coverage_pct=85.0, a11y_violations=[], bundle_within_budget=True
    )
    assert report.passed is False
