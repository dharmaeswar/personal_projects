from etf_analytics.in_kind import (
    InKindLine,
    MonitoredOrder,
    OrderMonitor,
    Trade,
    capture_order,
    negotiate_line,
    price_deviation_bps,
    rebalance_trades,
    rebalance_turnover,
)

LINE = InKindLine("UST 4.25% 2030", 12_000_000, 12_000_000, 99.50, 99.50)


def test_deviation_zero_at_reference():
    assert price_deviation_bps(LINE) == 0.0


def test_deviation_positive_when_broker_above_reference():
    line = InKindLine("Bond", 1_000_000, 1_000_000, 101.00, 100.00)
    assert price_deviation_bps(line) == 100.0


def test_capture_when_price_and_par_agree():
    assert negotiate_line(LINE)[0] == "CAPTURED"


def test_renegotiate_when_price_moderately_off():
    line = InKindLine("Bond", 1_000_000, 1_000_000, 100.40, 100.00)
    status, _ = negotiate_line(line)
    assert status == "RENEGOTIATE"  # 40 bps off, inside 2x tolerance


def test_reject_when_price_far_off():
    line = InKindLine("Bond", 1_000_000, 1_000_000, 101.00, 100.00)
    assert negotiate_line(line)[0] == "REJECTED"  # 100 bps off


def test_reject_when_broker_covers_too_little_par():
    line = InKindLine("Bond", 1_000_000, 500_000, 100.00, 100.00)
    status, reason = negotiate_line(line)
    assert status == "REJECTED"
    assert "50%" in reason


def test_reject_empty_offer():
    line = InKindLine("Bond", 1_000_000, 0, 0.0, 100.00)
    assert negotiate_line(line)[0] == "REJECTED"


def test_capture_order_summary_counts_and_fill_rate():
    lines = [
        LINE,
        InKindLine("Bond B", 8_000_000, 8_000_000, 100.40, 100.00),
        InKindLine("Bond C", 5_000_000, 1_000_000, 100.00, 100.00),
    ]
    summary = capture_order(lines)
    assert summary["captured"] == 1
    assert summary["renegotiate"] == 1
    assert summary["rejected"] == 1
    assert summary["fill_rate"] == 0.48  # 12m of 25m target par


def test_capture_order_rejects_empty():
    try:
        capture_order([])
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_rebalance_buys_underweight_and_sells_overweight():
    current = {"A": 10_000_000, "B": 10_000_000}
    prices = {"A": 100.00, "B": 100.00}
    trades = rebalance_trades(current, {"A": 0.75, "B": 0.25}, prices)
    by_name = {t.name: t for t in trades}
    assert by_name["A"].action == "BUY" and by_name["A"].par == 5_000_000.0
    assert by_name["B"].action == "SELL" and by_name["B"].par == 5_000_000.0


def test_rebalance_skips_dust_trades():
    current = {"A": 10_000_000, "B": 10_000_000}
    prices = {"A": 100.00, "B": 100.00}
    trades = rebalance_trades(current, {"A": 0.501, "B": 0.499}, prices)
    assert trades == []


def test_rebalance_rejects_weights_not_summing_to_one():
    try:
        rebalance_trades({"A": 1_000_000}, {"A": 0.5}, {"A": 100.0})
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_turnover_is_traded_share_of_total():
    trades = [Trade("A", "BUY", 5_000_000.0, 100.0),
              Trade("B", "SELL", 5_000_000.0, 100.0)]
    assert rebalance_turnover(trades, 20_000_000) == 0.5


def test_monitor_flags_stale_unfilled_orders():
    monitor = OrderMonitor(stale_after_min=30.0)
    monitor.add(MonitoredOrder("O1", "Bond A", placed_min=0.0,
                               target_par=1_000_000))
    monitor.add(MonitoredOrder("O2", "Bond B", placed_min=50.0,
                               target_par=1_000_000))
    stale = monitor.stale_orders(now_min=60.0)
    assert [o.order_id for o in stale] == ["O1"]


def test_monitor_ignores_filled_orders_when_checking_stale():
    monitor = OrderMonitor(stale_after_min=30.0)
    monitor.add(MonitoredOrder("O1", "Bond A", state="FILLED",
                               placed_min=0.0, target_par=1_000_000,
                               filled_par=1_000_000))
    assert monitor.stale_orders(now_min=60.0) == []


def test_monitor_flags_price_breach():
    monitor = OrderMonitor(price_tolerance_bps=25.0)
    monitor.add(MonitoredOrder("O1", "Bond A", last_price=101.00,
                               reference_price=100.00,
                               target_par=1_000_000))
    assert monitor.price_breaches() == [("O1", 100.0)]


def test_monitor_fill_rate_caps_at_one():
    monitor = OrderMonitor()
    monitor.add(MonitoredOrder("O1", "Bond A", filled_par=1_200_000,
                               target_par=1_000_000))
    assert monitor.fill_rate("O1") == 1.0


def test_monitor_rejects_duplicate_order_id():
    monitor = OrderMonitor()
    monitor.add(MonitoredOrder("O1", "Bond A"))
    try:
        monitor.add(MonitoredOrder("O1", "Bond B"))
    except ValueError:
        return
    raise AssertionError("expected ValueError")
