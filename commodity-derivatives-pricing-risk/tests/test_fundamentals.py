import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest
from commodities.fundamentals import *

def test_balance_and_stock_draw():
    b = supply_demand_balance(100, 20, 110, 15, 50)
    assert b["closing_inventory"] == 45 and b["balance"] == -5 and b["stock_draw"] == 5
    with pytest.raises(ValueError): supply_demand_balance(-1, 0, 0, 0, 0)

def test_days_cover_signal():
    assert inventory_signal(300, 10)["signal"] == "balanced"
    assert inventory_signal(100, 10)["signal"] == "tight"
    assert inventory_signal(500, 10)["signal"] == "comfortable"
    with pytest.raises(ValueError): days_of_cover(10, 0)

def test_netback_and_margin():
    assert arbitrage_netback(90, 80, 6, 1) == {"margin_per_unit": 3.0, "open": True}
    assert not arbitrage_netback(85, 80, 6)["open"]
    assert renewables_margin(4.0, 3.2, 0.5, 0.1)["positive"]

def test_fleet_and_update():
    assert fleet_utilization(60, 30, 10)["utilization"] == 0.6
    line = market_update("USGC", supply_demand_balance(100,20,110,15,50),
                         inventory_signal(300,10), arbitrage_netback(90,80,6,1))
    assert "deficit" in line and "arbitrage open" in line
