from fi_trading import Surveillance


def test_fat_finger_price_flagged():
    s = Surveillance()
    findings = s.check_order("UST-10Y", "BUY", 110.00, 10,
                             reference_price=99.50, avg_quantity=10.0)
    assert len(findings) == 1
    assert findings[0].rule == "FAT_FINGER_PRICE"
    assert findings[0].severity == "HIGH"


def test_small_price_move_not_flagged():
    s = Surveillance()
    findings = s.check_order("UST-10Y", "BUY", 99.60, 10,
                             reference_price=99.50, avg_quantity=10.0)
    assert findings == []


def test_fat_finger_size_flagged():
    s = Surveillance()
    findings = s.check_order("UST-10Y", "BUY", 99.50, 250,
                             reference_price=99.50, avg_quantity=10.0)
    assert [f.rule for f in findings] == ["FAT_FINGER_SIZE"]


def test_stale_quote_flagged():
    s = Surveillance(stale_after_ms=5000)
    assert s.check_quote_stale("UST-2Y", 6000)[0].rule == "STALE_QUOTE"
    assert s.check_quote_stale("UST-2Y", 4000) == []


def test_self_trade_flagged():
    s = Surveillance()
    findings = s.check_self_trade("SG-FI-001", "SG-FI-001", "T0001")
    assert findings[0].rule == "SELF_TRADE"
    assert s.check_self_trade("SG-FI-001", "SG-FI-002", "T0001") == []


def test_wash_trade_candidate():
    s = Surveillance()
    findings = s.check_wash("ACC-1", 25, 25, "UST-10Y", "2026-11-29")
    assert findings[0].rule == "WASH_TRADE_CANDIDATE"
    assert s.check_wash("ACC-1", 25, 10, "UST-10Y", "2026-11-29") == []
