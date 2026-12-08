"""Invoice-to-PO three-way matching — the AP automation step in the
Finance Operations platform.

An invoice matches a purchase order only when three things agree: the
invoice lines, the PO lines, and the goods receipt. Anything else is a
break that goes to a human with the exact reason, never auto-paid.
All data is synthetic and local.
"""

from __future__ import annotations

from dataclasses import dataclass, field

PRICE_TOLERANCE_MINOR = 50_000  # $500 price variance allowed per invoice
PRICE_TOLERANCE_PCT = 0.02  # 2% price variance allowed per line
APPROVAL_THRESHOLD_MINOR = 1_000_000  # $10,000 invoices need a human


@dataclass(frozen=True)
class PoLine:
    sku: str
    qty: int
    unit_price_minor: int  # cents


@dataclass(frozen=True)
class PurchaseOrder:
    po_id: str
    vendor: str
    lines: list[PoLine]
    status: str = "open"  # open | closed | cancelled

    @property
    def total_minor(self) -> int:
        return sum(line.qty * line.unit_price_minor for line in self.lines)


@dataclass(frozen=True)
class InvoiceLine:
    sku: str
    qty: int
    unit_price_minor: int


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    po_id: str
    vendor: str
    lines: list[InvoiceLine]
    date: str  # YYYY-MM-DD

    @property
    def total_minor(self) -> int:
        return sum(line.qty * line.unit_price_minor for line in self.lines)


@dataclass(frozen=True)
class GoodsReceipt:
    po_id: str
    sku: str
    qty_received: int


@dataclass
class MatchResult:
    invoice: Invoice
    status: str  # matched | price_variance | qty_variance | missing_po
    #            | missing_receipt | over_receipt | vendor_mismatch
    #            | po_closed | unknown_sku
    variance_minor: int = 0
    reasons: list[str] = field(default_factory=list)

    @property
    def requires_approval(self) -> bool:
        return (self.status != "matched"
                or self.invoice.total_minor >= APPROVAL_THRESHOLD_MINOR)


@dataclass
class MatchSummary:
    results: list[MatchResult]

    @property
    def matched(self) -> int:
        return sum(1 for r in self.results if r.status == "matched")

    @property
    def breaks(self) -> int:
        return len(self.results) - self.matched

    @property
    def auto_payable_minor(self) -> int:
        return sum(r.invoice.total_minor for r in self.results
                   if r.status == "matched"
                   and r.invoice.total_minor < APPROVAL_THRESHOLD_MINOR)


def match_invoice(invoice: Invoice, po: PurchaseOrder | None,
                  receipts: list[GoodsReceipt]) -> MatchResult:
    """Three-way match one invoice against its PO and receipts."""
    if po is None:
        return MatchResult(invoice, "missing_po",
                           reasons=[f"no PO {invoice.po_id} on file"])
    if po.vendor != invoice.vendor:
        return MatchResult(invoice, "vendor_mismatch", reasons=[
            f"invoice vendor {invoice.vendor} != PO vendor {po.vendor}"])
    if po.status != "open":
        return MatchResult(invoice, "po_closed",
                           reasons=[f"PO {po.po_id} is {po.status}"])
    received = {r.sku: r.qty_received for r in receipts
                if r.po_id == po.po_id}
    reasons: list[str] = []
    variance = 0
    status = "matched"
    for line in invoice.lines:
        po_line = next((pl for pl in po.lines if pl.sku == line.sku), None)
        if po_line is None:
            status = "unknown_sku"
            reasons.append(f"SKU {line.sku} is not on PO {po.po_id}")
            continue
        if line.qty > received.get(line.sku, 0):
            status = "missing_receipt"
            reasons.append(
                f"SKU {line.sku}: invoiced {line.qty}, received "
                f"{received.get(line.sku, 0)}")
        if line.qty > po_line.qty:
            if status == "matched":
                status = "over_receipt"
            reasons.append(
                f"SKU {line.sku}: invoiced {line.qty}, PO allows "
                f"{po_line.qty}")
        line_variance = (line.qty * line.unit_price_minor
                         - line.qty * po_line.unit_price_minor)
        variance += line_variance
        allowed = max(int(po_line.unit_price_minor * line.qty
                          * PRICE_TOLERANCE_PCT), 1)
        if abs(line_variance) > allowed and abs(line_variance) > 0:
            if status == "matched":
                status = "price_variance"
            reasons.append(
                f"SKU {line.sku}: unit price ${line.unit_price_minor / 100:,.2f} "
                f"vs PO ${po_line.unit_price_minor / 100:,.2f}")
        if line.qty != po_line.qty and status == "matched":
            status = "qty_variance"
            reasons.append(
                f"SKU {line.sku}: invoiced qty {line.qty} vs PO qty "
                f"{po_line.qty}")
    if status == "matched" and abs(variance) > PRICE_TOLERANCE_MINOR:
        status = "price_variance"
        reasons.append(f"total variance ${variance / 100:,.2f} over "
                       f"${PRICE_TOLERANCE_MINOR / 100:,.0f} tolerance")
    return MatchResult(invoice, status, variance_minor=variance,
                       reasons=reasons)


def match_all(invoices: list[Invoice], pos: list[PurchaseOrder],
              receipts: list[GoodsReceipt]) -> MatchSummary:
    """Match every invoice; POs are looked up by id."""
    po_by_id = {po.po_id: po for po in pos}
    return MatchSummary([
        match_invoice(inv, po_by_id.get(inv.po_id), receipts)
        for inv in invoices
    ])
