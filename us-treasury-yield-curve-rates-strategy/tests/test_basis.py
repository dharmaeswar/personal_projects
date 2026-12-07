"""Tests for Treasury cash-futures basis pricing."""

import pytest

from rates.basis import (
    DeliverableBond,
    basis_signal,
    basis_table,
    carry_points,
    cheapest_to_deliver,
    ctd_switch_analysis,
    gross_basis_bps,
    gross_basis_points,
    hedge_ratio_dv01,
    implied_repo_rate,
    net_basis_bps,
    net_basis_points,
    repo_specialness_bps,
)

FUTURES = 108.00
DAYS = 60

BOND_A = DeliverableBond("UST 4.25% 2030", 0.0425, 7.0, 99.50, 0.92, 0.045)
BOND_B = DeliverableBond("UST 3.75% 2033", 0.0375, 10.0, 96.25, 0.88, 0.045)
# Bond C trades special in repo (2% vs 4.5% general collateral).
BOND_C = DeliverableBond("UST 5.00% 2028", 0.05, 5.0, 101.75, 0.95, 0.02)

BASKET = [BOND_A, BOND_B, BOND_C]


def test_gross_basis():
    # A: 99.50 - 108.00*0.92 = 0.14 points = 14 bps
    assert gross_basis_points(BOND_A, FUTURES) == 0.14
    assert gross_basis_bps(BOND_A, FUTURES) == 14.0
    # B: 96.25 - 108.00*0.88 = 1.21 points
    assert gross_basis_points(BOND_B, FUTURES) == 1.21
    # C: 101.75 - 108.00*0.95 = -0.85 points (cash cheap vs futures)
    assert gross_basis_points(BOND_C, FUTURES) == -0.85


def test_carry():
    # A: coupon 4.25/6 = 0.7083, funding 0.045*99.50/6 = 0.7463
    assert carry_points(BOND_A, DAYS) == pytest.approx(-0.0379, abs=1e-4)
    # C: coupon 5.00/6 = 0.8333, funding 0.02*101.75/6 = 0.3392
    assert carry_points(BOND_C, DAYS) == pytest.approx(0.4942, abs=1e-4)
    with pytest.raises(ValueError):
        carry_points(BOND_A, 0)


def test_net_basis():
    # A: 0.14 - (-0.0379) = 0.1779 points = 17.79 bps
    assert net_basis_points(BOND_A, FUTURES, DAYS) == pytest.approx(0.1779, abs=1e-4)
    assert net_basis_bps(BOND_A, FUTURES, DAYS) == pytest.approx(17.79, abs=0.01)
    # C: -0.85 - 0.4942 = -1.3442 points (cheapest cash vs futures)
    assert net_basis_bps(BOND_C, FUTURES, DAYS) == pytest.approx(-134.42, abs=0.01)


def test_implied_repo():
    # A: (0.7083 - 0.14) / (99.50/6) = 3.43%
    assert implied_repo_rate(BOND_A, FUTURES, DAYS) == pytest.approx(0.034271, abs=1e-6)
    # B's cash price is rich vs futures, so its implied repo is negative.
    assert implied_repo_rate(BOND_B, FUTURES, DAYS) < 0


def test_basis_table_rows():
    rows = basis_table(BASKET, FUTURES, DAYS)
    assert [r["name"] for r in rows] == [
        "UST 4.25% 2030", "UST 3.75% 2033", "UST 5.00% 2028"]
    assert rows[0]["net_basis_bps"] == pytest.approx(17.79, abs=0.01)
    # C is cheap vs futures, so its implied repo (9.93%) is far above its
    # 2.0% actual special repo rate.
    assert rows[2]["implied_repo_pct"] == pytest.approx(9.93, abs=0.01)


def test_cheapest_to_deliver():
    # C has the most negative net basis, so it is the CTD.
    assert cheapest_to_deliver(BASKET, FUTURES, DAYS) == "UST 5.00% 2028"
    with pytest.raises(ValueError):
        cheapest_to_deliver([], FUTURES, DAYS)


def test_ctd_switch_when_specialness_is_lost():
    # A +1pp rise in the CTD's repo rate leaves the CTD unchanged.
    small = ctd_switch_analysis(BASKET, FUTURES, DAYS, 0.01)
    assert small == {"ctd_before": "UST 5.00% 2028",
                     "ctd_after": "UST 5.00% 2028", "switched": False}
    # A +9pp rise in the CTD's repo rate (2% special to 11%) makes A the CTD.
    big = ctd_switch_analysis(BASKET, FUTURES, DAYS, 0.09)
    assert big["ctd_before"] == "UST 5.00% 2028"
    assert big["ctd_after"] == "UST 4.25% 2030"
    assert big["switched"] is True


def test_hedge_ratio():
    assert hedge_ratio_dv01(0.0008, 0.0006) == pytest.approx(1.3333, abs=1e-4)
    with pytest.raises(ValueError):
        hedge_ratio_dv01(0.0008, 0.0)


def test_repo_specialness():
    # 4.5% GC repo vs 2.0% special repo = 250 bps of specialness.
    assert repo_specialness_bps(0.045, 0.02) == 250.0


def test_basis_signal_bands():
    assert basis_signal(-134.42) == "LONG_BASIS"
    assert basis_signal(130.69) == "SHORT_BASIS"
    assert basis_signal(5.0) == "FLAT"
    assert basis_signal(-10.0) == "FLAT"
