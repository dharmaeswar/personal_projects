"""Tests for the harvester and the rebalancer."""

from sma.harvester import Harvester, Rebalancer, find_substitute
from sma.tax_lots import TaxLotBook
from sma.universe import benchmark_weights, generate_prices


def test_substitute_is_same_sector_and_not_held():
    prices = generate_prices(seed=7)
    held = {"AAA", "AAB"}
    sub, corr = find_substitute("AAA", prices, held)
    assert sub is not None
    assert sub not in held
    assert sub != "AAA"
    # AAA is Technology; the substitute must be a Technology name.
    from sma.universe import sector_of
    assert sector_of(sub) == "Technology"
    assert -1.0 <= corr <= 1.0


def test_harvester_harvests_loser_and_buys_substitute():
    prices = generate_prices(seed=42)
    book = TaxLotBook()
    # Buy AAA at its day-0 price, then harvest on a day it has fallen.
    book.buy("AAA", 1000, prices["AAA"][0], day=0)
    harvester = Harvester(book, prices, loss_threshold=0.05,
                          min_loss_dollars=100.0)
    harvested = False
    for day in range(1, 252):
        price = prices["AAA"][day]
        loss_pct = (prices["AAA"][0] - price) / prices["AAA"][0]
        if loss_pct >= 0.05:
            done = harvester.scan(day)
            assert len(done) == 1
            assert done[0]["sold"] == "AAA"
            assert done[0]["loss_harvested"] > 0
            assert done[0]["substitute"] is not None
            assert book.shares_held("AAA") == 0
            harvested = True
            break
    assert harvested, "seeded AAA path never fell 5% in a year"


def test_harvester_skips_wash_sale_blocked_lot():
    prices = generate_prices(seed=42)
    book = TaxLotBook()
    book.buy("AAA", 1000, prices["AAA"][0], day=0)
    harvester = Harvester(book, prices, loss_threshold=0.05,
                          min_loss_dollars=100.0)
    for day in range(11, 252):
        price = prices["AAA"][day]
        if (prices["AAA"][0] - price) / prices["AAA"][0] >= 0.05:
            # A buy 5 days before the scan blocks the wash sale.
            book.buy("AAA", 10, prices["AAA"][day - 5], day=day - 5)
            done = harvester.scan(day)
            assert done == []
            return
    raise AssertionError("seeded AAA path never fell 5% in a year")


def test_rebalancer_restores_target_weights():
    prices = generate_prices(seed=3)
    book = TaxLotBook()
    weights = benchmark_weights()
    capital = 1_000_000.0
    for ticker, w in weights.items():
        book.buy(ticker, w * capital / prices[ticker][0],
                 prices[ticker][0], day=0)
    rebalancer = Rebalancer(book, prices, tolerance=0.002)
    # Drift the portfolio 100 days, then rebalance.
    trades = rebalancer.rebalance(100)
    assert len(trades) > 0
    after = rebalancer.weights(100)
    for ticker, target in weights.items():
        assert abs(after.get(ticker, 0.0) - target) <= 0.0025
