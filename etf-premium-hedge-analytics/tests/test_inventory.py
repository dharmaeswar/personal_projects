"""Tests for etf_analytics.inventory: exposure, concentration, P&L
attribution and DV01-limit sizing on a synthetic desk book."""

import pytest

from etf_analytics.inventory import (
    InventoryPosition,
    concentration,
    inventory_value,
    max_additional_par,
    pnl_attribution,
    position_value,
    sector_exposure,
    size_check,
    total_dv01,
)


def _book():
    return [
        InventoryPosition("UST 4.25% 2030", "rates", 12_000_000, 99.40, 99.50, 4.25, 9_600.0),
        InventoryPosition("UST 3.75% 2033", "rates", 10_000_000, 96.10, 96.25, 3.75, 8_800.0),
        InventoryPosition("IG Corp 5.10% 2029", "credit", 8_000_000, 101.60, 101.75, 5.10, 6_400.0),
        InventoryPosition("HY Corp 6.80% 2028", "credit", 5_000_000, 97.00, 97.10, 6.80, 2_500.0),
        InventoryPosition("MBS 5.50% 2054", "securitized", 9_000_000, 99.70, 99.80, 5.50, 7_200.0),
    ]


def test_position_value_uses_price_per_100_par():
    pos = InventoryPosition("T", "rates", 1_000_000, 99.0, 100.0, 4.0, 800.0)
    assert position_value(pos) == 1_000_000.0


def test_position_value_rejects_negative_par():
    pos = InventoryPosition("T", "rates", -1.0, 99.0, 100.0, 4.0, 800.0)
    with pytest.raises(ValueError):
        position_value(pos)


def test_inventory_value_sums_positions():
    assert inventory_value(_book()) == pytest.approx(43_542_000.0)


def test_inventory_value_rejects_empty_book():
    with pytest.raises(ValueError):
        inventory_value([])


def test_total_dv01_sums_positions():
    assert total_dv01(_book()) == pytest.approx(34_500.0)


def test_sector_exposure_shares_sum_to_100():
    exposure = sector_exposure(_book())
    assert sum(slot["share_pct"] for slot in exposure.values()) == pytest.approx(100.0, abs=0.02)
    assert exposure["rates"]["value"] == pytest.approx(21_565_000.0)
    assert exposure["credit"]["dv01"] == pytest.approx(8_900.0)


def test_concentration_hhi_and_largest():
    conc = concentration(_book())
    assert conc["largest_name"] == "UST 4.25% 2030"
    assert conc["largest_share_pct"] == pytest.approx(27.42, abs=0.01)
    assert 0.0 < conc["hhi"] < 1.0


def test_concentration_single_position_is_fully_concentrated():
    conc = concentration([_book()[0]])
    assert conc["hhi"] == 1.0
    assert conc["largest_share_pct"] == 100.0


def test_pnl_attribution_splits_carry_and_mark():
    # One day: carry = 12,000,000 * 4.25% / 360 = 1,416.67;
    # mark = 12,000,000 * (99.50 - 99.40) / 100 = 12,000.
    result = pnl_attribution([_book()[0]], days=1)
    assert result["carry"] == pytest.approx(1_416.67)
    assert result["mark"] == pytest.approx(12_000.0)
    assert result["total"] == pytest.approx(13_416.67)


def test_pnl_attribution_totals_match_rows():
    result = pnl_attribution(_book(), days=1)
    assert result["carry"] == pytest.approx(
        sum(row["carry"] for row in result["positions"]))
    assert result["mark"] == pytest.approx(
        sum(row["mark"] for row in result["positions"]))
    assert result["total"] == pytest.approx(result["carry"] + result["mark"])


def test_pnl_attribution_zero_days_has_no_carry():
    result = pnl_attribution([_book()[0]], days=0)
    assert result["carry"] == 0.0
    assert result["mark"] == pytest.approx(12_000.0)


def test_pnl_attribution_rejects_negative_days():
    with pytest.raises(ValueError):
        pnl_attribution(_book(), days=-1)


def test_size_check_within_limit():
    check = size_check(_book(), 50_000.0)
    assert check["total_dv01"] == pytest.approx(34_500.0)
    assert check["utilization_pct"] == pytest.approx(69.0)
    assert check["headroom"] == pytest.approx(15_500.0)
    assert check["breach"] is False


def test_size_check_breach_when_over_limit():
    check = size_check(_book(), 30_000.0)
    assert check["breach"] is True
    assert check["headroom"] == pytest.approx(-4_500.0)


def test_size_check_rejects_non_positive_limit():
    with pytest.raises(ValueError):
        size_check(_book(), 0)


def test_max_additional_par_uses_headroom():
    # $15,500 of headroom at $0.0008 DV01 per $1 par fits $19,375,000 par.
    assert max_additional_par(15_500.0, 0.0008) == pytest.approx(19_375_000.0)


def test_max_additional_par_is_zero_without_headroom():
    assert max_additional_par(0.0, 0.0008) == 0.0
    assert max_additional_par(-100.0, 0.0008) == 0.0


def test_max_additional_par_rejects_non_positive_dv01_per_par():
    with pytest.raises(ValueError):
        max_additional_par(15_500.0, 0.0)
