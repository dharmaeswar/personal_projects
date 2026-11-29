"""End-to-end demo test: the full pipeline runs and reports."""

from run_demo import run_demo


def test_demo_report():
    report = run_demo(seed=7)
    assert report["symbols"] == ["BRL-5Y", "SOFR-3M", "UST-10Y", "UST-2Y", "UST-30Y", "UST-5Y"]
    assert report["rfq"]["quotes"] == 3
    assert report["rfq"]["winner"] in ("Dealer-A", "Dealer-B", "Dealer-C")
    assert report["book"]["trades"] == 2
    assert report["book"]["trade_prices"] == [97.48, 97.52]
    assert report["oms"]["state"] == "FILLED"
    assert report["oms"]["allocations"] == 2
    assert report["analytics"]["fills"] == 2
    rules = [f.split(" ")[0] for f in report["findings"]]
    assert rules == ["FAT_FINGER_PRICE", "STALE_QUOTE", "SELF_TRADE"]
