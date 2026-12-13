import pytest

from sf_cashflow.abs_research import (
    AbsSector, annualized_net_loss, breakeven_cdr_multiple, ce_coverage,
    delinquency_pipeline, excess_spread, expected_cumulative_loss,
    macro_stress, publication_summary, relative_value_screen, sector_report,
    spread_per_unit_loss, synthetic_remittance_snapshot,
)


@pytest.fixture
def sectors():
    return synthetic_remittance_snapshot()


def test_snapshot_covers_jd_sectors(sectors):
    assert [s.name for s in sectors] == [
        "Auto", "Credit Card", "Consumer Loan", "Student Loan",
        "Equipment", "Esoteric"]


def test_annualized_net_loss_is_cdr_times_severity(sectors):
    auto = sectors[0]
    assert annualized_net_loss(auto) == pytest.approx(0.018 * 0.45)


def test_excess_spread_identity(sectors):
    card = sectors[1]
    expected = card.wac - card.bond_coupon - card.servicing_fee \
        - annualized_net_loss(card)
    assert excess_spread(card) == pytest.approx(expected)
    assert excess_spread(card) > 0  # high-WAC card collateral


def test_delinquency_pipeline_shares(sectors):
    student = sectors[3]
    pipe = delinquency_pipeline(student)
    assert pipe["total_30_plus"] == pytest.approx(0.041 + 0.020 + 0.026)
    assert 0 < pipe["late_stage_share"] < 1


def test_ce_coverage_falls_under_stress(sectors):
    for sector in sectors:
        assert ce_coverage(sector, cdr_multiplier=2.0) \
            < ce_coverage(sector)


def test_breakeven_multiple_consumes_ce(sectors):
    for sector in sectors:
        multiple = breakeven_cdr_multiple(sector)
        assert expected_cumulative_loss(sector, multiple) \
            == pytest.approx(sector.credit_enhancement)


def test_spread_per_unit_loss_positive(sectors):
    assert all(spread_per_unit_loss(s) > 0 for s in sectors)


def test_relative_value_screen_sorted_and_flagged(sectors):
    rows = relative_value_screen(sectors)
    ratios = [r["spread_per_unit_loss"] for r in rows]
    assert ratios == sorted(ratios, reverse=True)
    assert {r["flag"] for r in rows} <= {"cheap", "fair", "rich"}


def test_macro_stress_raises_net_loss(sectors):
    for sector in sectors:
        result = macro_stress(sector)
        assert result["stressed_net_loss"] > annualized_net_loss(sector)
        assert result["cdr_multiplier"] > 1


def test_sector_report_keys(sectors):
    report = sector_report(sectors[0])
    assert report["ce_coverage"] > 1
    assert report["new_issuance"] == sectors[0].new_issuance


def test_publication_summary_mentions_movers_and_issuance(sectors):
    text = "\n".join(publication_summary(sectors))
    assert "Esoteric" in text  # widest spread mover (+14bp)
    assert "new issuance" in text
    assert "relative value" in text


def test_invalid_sector_rejected():
    bad = AbsSector("Bad", 1e9, 0.05, 0.04, 0.01, 0.01, 0.01, 0.01,
                    1.5, 0.1, 0.5, 0.1, 100, 0, 2.0, 0)
    with pytest.raises(ValueError):
        bad.validate()
