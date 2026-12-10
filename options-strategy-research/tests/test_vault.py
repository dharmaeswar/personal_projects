from options.vault import (Pool, VaultConfig, backtest, eligible, monitor,
                           rebalance_trades, seeded_pool_history,
                           target_weights)

CFG = VaultConfig()


def pool(name="a", apy=0.08, util=0.7, liq=10e6, risk=0.3):
    return Pool(name, apy, util, liq, risk)


def test_eligibility_gates():
    assert eligible(pool(), CFG)
    assert not eligible(pool(liq=500_000), CFG)
    assert not eligible(pool(util=0.95), CFG)
    assert not eligible(pool(risk=0.9), CFG)
    assert not eligible(pool(apy=0.0), CFG)


def test_weights_respect_cap_and_cash_buffer():
    pools = [pool("a", 0.20, risk=0.1), pool("b", 0.05), pool("c", 0.04)]
    w = target_weights(pools, CFG)
    assert max(w.values()) <= CFG.max_weight_per_pool + 1e-9
    assert abs(sum(w.values()) - (1 - CFG.cash_buffer)) < 1e-9


def test_higher_risk_adjusted_yield_gets_more():
    w = target_weights([pool("hi", 0.10, risk=0.2),
                        pool("lo", 0.05, risk=0.6),
                        pool("mid", 0.06, risk=0.4)], CFG)
    assert w["hi"] > w["mid"] > w["lo"]


def test_no_eligible_pools_gives_no_weights():
    assert target_weights([pool(risk=0.99)], CFG) == {}


def test_rebalance_only_on_band_breach():
    cur = {"a": 0.40, "b": 0.30}
    assert rebalance_trades(cur, {"a": 0.42, "b": 0.30}, CFG) == {}
    trades = rebalance_trades(cur, {"a": 0.30, "b": 0.40}, CFG)
    assert abs(trades["a"] + 0.10) < 1e-9 and abs(trades["b"] - 0.10) < 1e-9


def test_monitor_flags_breaches():
    pools = [pool("a", util=0.97), pool("b", liq=100_000)]
    alerts = monitor(pools, {"a": 0.50, "b": 0.20, "gone": 0.10}, CFG)
    text = " ".join(alerts)
    assert "over cap" in text and "utilization" in text
    assert "liquidity" in text and "missing" in text


def test_backtest_seeded_is_deterministic_and_positive():
    hist = seeded_pool_history(180, seed=7)
    r1, r2 = backtest(hist), backtest(hist)
    assert r1.final_value == r2.final_value
    assert r1.total_return > 0
    assert 0 <= r1.max_drawdown < 0.05
    assert r1.rebalances >= 1
    assert len(r1.daily_values) == 181


def test_backtest_costs_reduce_value():
    hist = seeded_pool_history(180, seed=7)
    assert backtest(hist, cost_bps=50).final_value < backtest(hist, cost_bps=0).final_value
