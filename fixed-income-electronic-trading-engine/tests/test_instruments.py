import pytest

from fi_trading import DESK_UNIVERSE, FixedIncomeInstrument


def test_universe_has_six_instruments():
    assert len(DESK_UNIVERSE) == 6
    assert {i.symbol for i in DESK_UNIVERSE} == {
        "UST-2Y", "UST-5Y", "UST-10Y", "UST-30Y", "SOFR-3M", "BRL-5Y"}


def test_valid_price_on_tick():
    inst = FixedIncomeInstrument("UST-10Y", "10Y", "US Treasuries", 4.5, 10.0)
    assert inst.is_valid_price(99.50)
    assert not inst.is_valid_price(99.505)
    assert not inst.is_valid_price(0)
    assert not inst.is_valid_price(-1.0)


def test_accrued_interest():
    inst = FixedIncomeInstrument("UST-5Y", "5Y", "US Treasuries", 4.0, 5.0)
    assert inst.accrued_days(90) == pytest.approx(1.0)
    assert inst.accrued_days(0) == 0.0
