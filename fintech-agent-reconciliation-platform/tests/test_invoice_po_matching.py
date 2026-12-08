from fintech_agents.invoice_po_matching import (
    GoodsReceipt, Invoice, InvoiceLine, PurchaseOrder, PoLine, match_all,
    match_invoice,
)


def _po():
    return PurchaseOrder("PO-100", "Acme Cloud", [
        PoLine("SEAT", 10, 50_000), PoLine("SUPPORT", 1, 120_000)])


def _inv(**kw):
    base = {"invoice_id": "INV-1", "po_id": "PO-100", "vendor": "Acme Cloud",
            "lines": [InvoiceLine("SEAT", 10, 50_000),
                      InvoiceLine("SUPPORT", 1, 120_000)],
            "date": "2026-12-01"}
    base.update(kw)
    return Invoice(**base)


def _receipts():
    return [GoodsReceipt("PO-100", "SEAT", 10),
            GoodsReceipt("PO-100", "SUPPORT", 1)]


def test_clean_three_way_match():
    out = match_invoice(_inv(), _po(), _receipts())
    assert out.status == "matched"
    assert out.variance_minor == 0
    assert not out.requires_approval


def test_missing_po_is_a_break():
    out = match_invoice(_inv(po_id="PO-999"), None, _receipts())
    assert out.status == "missing_po"
    assert out.requires_approval


def test_price_variance_beyond_tolerance():
    inv = _inv(lines=[InvoiceLine("SEAT", 10, 60_000),
                      InvoiceLine("SUPPORT", 1, 120_000)])
    out = match_invoice(inv, _po(), _receipts())
    assert out.status == "price_variance"
    assert out.variance_minor == 100_000
    assert any("SEAT" in r for r in out.reasons)


def test_small_price_move_within_tolerance_passes():
    inv = _inv(lines=[InvoiceLine("SEAT", 10, 50_500),
                      InvoiceLine("SUPPORT", 1, 120_000)])
    out = match_invoice(inv, _po(), _receipts())
    assert out.status == "matched"


def test_invoice_over_received_qty_is_missing_receipt():
    receipts = [GoodsReceipt("PO-100", "SEAT", 6),
                GoodsReceipt("PO-100", "SUPPORT", 1)]
    out = match_invoice(_inv(), _po(), receipts)
    assert out.status == "missing_receipt"
    assert any("SEAT" in r for r in out.reasons)


def test_unknown_sku_flagged():
    inv = _inv(lines=[InvoiceLine("TRAINING", 2, 10_000)])
    out = match_invoice(inv, _po(), _receipts())
    assert out.status == "unknown_sku"


def test_vendor_mismatch_flagged():
    out = match_invoice(_inv(vendor="Other Vendor"), _po(), _receipts())
    assert out.status == "vendor_mismatch"


def test_closed_po_flagged():
    po = PurchaseOrder("PO-100", "Acme Cloud",
                       [PoLine("SEAT", 10, 50_000)], status="closed")
    out = match_invoice(_inv(lines=[InvoiceLine("SEAT", 10, 50_000)]),
                        po, _receipts())
    assert out.status == "po_closed"


def test_large_matched_invoice_still_needs_approval():
    po = PurchaseOrder("PO-200", "Acme Cloud",
                       [PoLine("SEAT", 100, 50_000)])
    inv = Invoice("INV-9", "PO-200", "Acme Cloud",
                  [InvoiceLine("SEAT", 100, 50_000)], "2026-12-01")
    out = match_invoice(inv, po, [GoodsReceipt("PO-200", "SEAT", 100)])
    assert out.status == "matched"
    assert out.requires_approval  # $50,000 over the $10,000 threshold


def test_match_all_summary_counts():
    summary = match_all(
        [_inv(), _inv(invoice_id="INV-2", po_id="PO-999")],
        [_po()], _receipts())
    assert summary.matched == 1
    assert summary.breaks == 1
    assert summary.auto_payable_minor == 620_000
