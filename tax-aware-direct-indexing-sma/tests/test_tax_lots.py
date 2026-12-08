"""Tests for tax-lot accounting: FIFO sales, realised gains/losses,
and the wash-sale guard."""

from sma.tax_lots import TaxLotBook


def test_fifo_realises_gain_and_loss():
    book = TaxLotBook()
    book.buy("AAA", 100, 50.0, day=0)
    book.buy("AAA", 100, 60.0, day=5)
    # Sell after day 35 so neither buy is inside the 30-day wash-sale window.
    sale = book.sell("AAA", 150, 55.0, day=40)
    # FIFO: 100 shares at 50 -> +500 gain; 50 shares at 60 -> -250 loss.
    assert sale.realized_gain == 500.0
    assert sale.realized_loss == 250.0
    assert book.shares_held("AAA") == 50
    assert book.realized_gain == 500.0
    assert book.realized_loss == 250.0


def test_sell_more_than_held_raises():
    book = TaxLotBook()
    book.buy("AAA", 10, 50.0, day=0)
    try:
        book.sell("AAA", 20, 55.0, day=1)
    except ValueError:
        return
    raise AssertionError("expected ValueError for oversell")


def test_wash_sale_disallows_loss_when_bought_within_30_days():
    book = TaxLotBook()
    book.buy("AAA", 100, 50.0, day=0)
    book.buy("AAA", 10, 48.0, day=20)  # buy within 30 days of the sale
    sale = book.sell("AAA", 100, 40.0, day=25)
    # FIFO sells the day-0 lot at a 1,000 loss, but the day-20 buy blocks it.
    assert sale.realized_loss == 0.0
    assert sale.wash_sale_disallowed == 1000.0
    assert book.wash_sale_disallowed == 1000.0


def test_loss_allowed_when_no_recent_buy():
    book = TaxLotBook()
    book.buy("AAA", 100, 50.0, day=0)
    sale = book.sell("AAA", 100, 40.0, day=60)
    assert sale.realized_loss == 1000.0
    assert sale.wash_sale_disallowed == 0.0


def test_unrealized_gain_and_cost():
    book = TaxLotBook()
    book.buy("AAA", 100, 50.0, day=0)
    gain, cost = book.unrealized("AAA", 55.0)
    assert gain == 500.0
    assert cost == 5000.0
