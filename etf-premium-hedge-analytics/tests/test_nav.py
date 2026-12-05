import pytest

from etf_analytics.nav import (
    BasketBond,
    basket_value,
    inav_per_share,
    premium_discount_bps,
    premium_summary,
    stale_share,
)

BONDS = [
    BasketBond("UST 4.25% 2030", 12_000_000, 99.50),
    BasketBond("IG Corp 5.10% 2029", 8_000_000, 101.75),
    BasketBond("HY Corp 6.80% 2028", 5_000_000, 97.10, stale=True),
]


def test_basket_value_sums_par_times_price():
    assert basket_value(BONDS) == pytest.approx(
        12_000_000 * 0.995 + 8_000_000 * 1.0175 + 5_000_000 * 0.971
    )


def test_basket_value_empty_rejected():
    with pytest.raises(ValueError):
        basket_value([])


def test_inav_divides_by_shares():
    assert inav_per_share(BONDS, 1_000_000) == pytest.approx(
        basket_value(BONDS) / 1_000_000
    )


def test_inav_zero_shares_rejected():
    with pytest.raises(ValueError):
        inav_per_share(BONDS, 0)


def test_premium_positive_when_price_above_nav():
    assert premium_discount_bps(26.42, 26.00) == pytest.approx(161.54, abs=0.01)


def test_discount_negative_when_price_below_nav():
    assert premium_discount_bps(25.50, 26.00) == pytest.approx(-192.31, abs=0.01)


def test_premium_zero_at_nav():
    assert premium_discount_bps(26.00, 26.00) == 0.0


def test_stale_share_counts_only_stale_bonds():
    stale_value = 5_000_000 * 0.971
    assert stale_share(BONDS) == pytest.approx(stale_value / basket_value(BONDS))


def test_premium_summary_rounds_fields():
    summary = premium_summary(BONDS, 1_000_000, 26.42)
    assert summary["inav_per_share"] == round(basket_value(BONDS) / 1_000_000, 4)
    assert summary["premium_bps"] == round(
        (26.42 - basket_value(BONDS) / 1_000_000)
        / (basket_value(BONDS) / 1_000_000) * 10_000,
        2,
    )
