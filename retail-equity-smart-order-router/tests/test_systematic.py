from router.systematic import (Security, capped_weights, composite_score,
                               exclusion_reasons, rebalance_trades, screen,
                               seeded_universe, sector_attribution)


def test_screen_excludes_unfit_securities():
    kept, excluded = screen(seeded_universe())
    assert {s.ticker for s in kept} == {"AAA", "BBB", "CCC", "FFF", "HHH"}
    assert "low operating-earnings purity" in excluded["DDD"]
    assert any("leverage" in r for r in excluded["EEE"])
    assert "high business risk" in excluded["GGG"]


def test_ranking_is_by_composite_descending():
    kept, _ = screen(seeded_universe())
    scores = [composite_score(s) for s in kept]
    assert scores == sorted(scores, reverse=True)


def test_negative_earnings_excluded():
    s = Security("ZZZ", "Energy", 10, -0.02, 0.9, 0.5, 5.0, 0.3)
    assert exclusion_reasons(s)


def test_capped_weights_sum_to_one_and_respect_cap():
    kept, _ = screen(seeded_universe())
    w = capped_weights(kept, cap=0.30)
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert max(w.values()) <= 0.30 + 1e-9


def test_sector_attribution_contributions():
    kept, _ = screen(seeded_universe())
    w = capped_weights(kept, cap=0.30)
    returns = {s.ticker: 0.02 for s in kept}
    bench = {"Industrials": 0.2, "Financials": 0.4, "Health Care": 0.2, "Technology": 0.2}
    attr = sector_attribution(kept, w, returns, bench)
    assert abs(sum(a["contribution"] for a in attr.values()) - 0.02) < 1e-9
    assert abs(sum(a["weight"] for a in attr.values()) - 1.0) < 1e-9


def test_rebalance_trades_to_target_and_exits_excluded():
    trades = rebalance_trades({"AAA": 100, "DDD": 50}, {"AAA": 0.5, "BBB": 0.5},
                              {"AAA": 50, "BBB": 80, "DDD": 40}, 20000)
    assert trades["AAA"] == 100.0   # target 200 shares
    assert trades["BBB"] == 125.0
    assert trades["DDD"] == -50.0   # excluded name fully sold
