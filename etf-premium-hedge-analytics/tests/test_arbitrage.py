from etf_analytics.arbitrage import (
    CreationCosts,
    arbitrage_signal,
    arbitrage_table,
    total_cost_bps,
)

COSTS = CreationCosts()  # 3 + 4 + 2 = 9 bps


def test_total_cost_sums_components():
    assert total_cost_bps(COSTS) == 9.0


def test_create_when_premium_beats_cost_plus_buffer():
    signal, edge = arbitrage_signal(15.0, COSTS)
    assert signal == "CREATE"
    assert edge == 6.0  # 15 - 9


def test_redeem_when_discount_beats_cost_plus_buffer():
    signal, edge = arbitrage_signal(-14.0, COSTS)
    assert signal == "REDEEM"
    assert edge == 5.0  # 14 - 9


def test_hold_inside_cost_band():
    assert arbitrage_signal(9.5, COSTS)[0] == "HOLD"
    assert arbitrage_signal(-9.5, COSTS)[0] == "HOLD"
    assert arbitrage_signal(0.0, COSTS)[0] == "HOLD"


def test_hold_exactly_at_cost_plus_buffer():
    assert arbitrage_signal(10.0, COSTS)[0] == "HOLD"


def test_table_maps_each_premium():
    table = arbitrage_table([15.0, 0.0, -14.0], COSTS)
    assert [row["signal"] for row in table] == ["CREATE", "HOLD", "REDEEM"]


def test_higher_costs_shrink_create_edge():
    expensive = CreationCosts(fee_bps=6.0, basket_spread_bps=8.0, hedge_cost_bps=4.0)
    signal, edge = arbitrage_signal(15.0, expensive)
    assert signal == "HOLD"
    assert total_cost_bps(expensive) == 18.0
