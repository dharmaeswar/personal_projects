"""Tests for pre-trade checks. Hand-computed: a 500 bps collar on a
100.00 mid allows 105.00 but rejects 106.00 (600 bps); a 100mm
notional cap rejects 1,000,000 units at 150.00 (150mm)."""

from fi_trading.pretrade import (
    OrderRequest,
    PreTradeChecks,
    PreTradeLimits,
)


def _checks() -> PreTradeChecks:
    return PreTradeChecks(
        PreTradeLimits(
            max_quantity=1_000_000,
            max_notional=100_000_000.0,
            price_collar_bps=500.0,
            restricted_symbols=frozenset({"RESTRICTED-1"}),
        )
    )


def test_clean_limit_order_approved():
    checks = _checks()
    ok, reasons = checks.approve(
        OrderRequest("C-001", "UST-10Y", "BUY", 100, 100.00), 100.00
    )
    assert ok and reasons == []


def test_duplicate_client_order_id_rejected():
    checks = _checks()
    order = OrderRequest("C-001", "UST-10Y", "BUY", 100, 100.00)
    assert checks.approve(order, 100.00)[0] is True
    ok, reasons = checks.approve(order, 100.00)
    assert ok is False
    assert any(r.startswith("DUPLICATE_CL_ORD_ID") for r in reasons)


def test_rejected_id_is_not_recorded():
    checks = _checks()
    bad = OrderRequest("C-002", "UST-10Y", "BUY", 2_000_000, 100.00)
    ok, reasons = checks.approve(bad, 100.00)
    assert ok is False
    good = OrderRequest("C-002", "UST-10Y", "BUY", 100, 100.00)
    ok, reasons = checks.approve(good, 100.00)
    assert ok and reasons == []


def test_quantity_over_limit_rejected():
    checks = _checks()
    ok, reasons = checks.approve(
        OrderRequest("C-003", "UST-10Y", "BUY", 1_000_001, 100.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("QUANTITY_OVER_LIMIT") for r in reasons)


def test_notional_over_limit_rejected():
    checks = _checks()
    # 1,000,000 units at 150.00 = 150mm notional, over the 100mm cap,
    # while quantity itself is exactly at the limit.
    ok, reasons = checks.approve(
        OrderRequest("C-004", "UST-10Y", "BUY", 1_000_000, 150.00), 150.00
    )
    assert ok is False
    assert any(r.startswith("NOTIONAL_OVER_LIMIT") for r in reasons)
    assert not any(r.startswith("QUANTITY_OVER_LIMIT") for r in reasons)


def test_price_collar_boundary():
    checks = _checks()
    # 105.00 vs 100.00 mid is exactly 500 bps: inside the collar.
    ok, _ = checks.approve(
        OrderRequest("C-005", "UST-10Y", "BUY", 100, 105.00), 100.00
    )
    assert ok is True
    # 106.00 vs 100.00 mid is 600 bps: outside the collar.
    ok, reasons = checks.approve(
        OrderRequest("C-006", "UST-10Y", "BUY", 100, 106.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("PRICE_OUTSIDE_COLLAR") for r in reasons)


def test_market_order_uses_mid_for_notional():
    checks = _checks()
    ok, reasons = checks.approve(
        OrderRequest("C-007", "UST-10Y", "BUY", 500), 100.00
    )
    assert ok and reasons == []


def test_restricted_symbol_and_bad_side_rejected():
    checks = _checks()
    ok, reasons = checks.approve(
        OrderRequest("C-008", "RESTRICTED-1", "BUY", 100, 100.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("RESTRICTED_SYMBOL") for r in reasons)
    ok, reasons = checks.approve(
        OrderRequest("C-009", "UST-10Y", "HOLD", 100, 100.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("INVALID_SIDE") for r in reasons)


def test_non_positive_quantity_and_price_rejected():
    checks = _checks()
    ok, reasons = checks.approve(
        OrderRequest("C-010", "UST-10Y", "BUY", 0, 100.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("NON_POSITIVE_QUANTITY") for r in reasons)
    ok, reasons = checks.approve(
        OrderRequest("C-011", "UST-10Y", "BUY", 100, -5.00), 100.00
    )
    assert ok is False
    assert any(r.startswith("NON_POSITIVE_PRICE") for r in reasons)
