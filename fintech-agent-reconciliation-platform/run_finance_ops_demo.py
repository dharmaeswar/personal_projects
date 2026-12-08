"""Demo: Finance Operations platform — invoice-to-PO matching and
payroll anomaly checks for the Vercel Senior Finance Engineer shape.

Run:  python run_finance_ops_demo.py
Expected: 5 invoices matched 1/5 (4 breaks: 1 price variance, 2
missing receipt, 1 missing PO), $6,200 auto-payable, 6 payroll records checked with
4 anomalies (2 held), 2 clean.
"""

from fintech_agents.invoice_po_matching import (
    GoodsReceipt, Invoice, InvoiceLine, PurchaseOrder, PoLine, match_all)
from fintech_agents.payroll_anomaly import PayRecord, check_payroll

POS = [
    PurchaseOrder("PO-100", "Acme Cloud", [
        PoLine("SEAT", 10, 50_000), PoLine("SUPPORT", 1, 120_000)]),
    PurchaseOrder("PO-101", "Acme Cloud", [
        PoLine("SEAT", 5, 50_000)]),
]

INVOICES = [
    Invoice("INV-1", "PO-100", "Acme Cloud",
            [InvoiceLine("SEAT", 10, 50_000),
             InvoiceLine("SUPPORT", 1, 120_000)], "2026-12-01"),
    Invoice("INV-2", "PO-101", "Acme Cloud",
            [InvoiceLine("SEAT", 5, 50_000)], "2026-12-02"),
    Invoice("INV-3", "PO-100", "Acme Cloud",
            [InvoiceLine("SEAT", 10, 60_000),
             InvoiceLine("SUPPORT", 1, 120_000)], "2026-12-03"),
    Invoice("INV-4", "PO-101", "Acme Cloud",
            [InvoiceLine("SEAT", 5, 50_000)], "2026-12-04"),
    Invoice("INV-5", "PO-999", "Acme Cloud",
            [InvoiceLine("SEAT", 1, 50_000)], "2026-12-05"),
]

RECEIPTS = [
    GoodsReceipt("PO-100", "SEAT", 10),
    GoodsReceipt("PO-100", "SUPPORT", 1),
    GoodsReceipt("PO-101", "SEAT", 3),
]

PRIOR_PAYROLL = [
    PayRecord("E1", "Ana", "2026-10", 500_000, 380_000, 160.0, 0.0,
              bank_account_last4="1234"),
    PayRecord("E2", "Ben", "2026-10", 600_000, 450_000, 160.0, 5.0,
              bank_account_last4="2345"),
    PayRecord("E3", "Cid", "2026-10", 400_000, 300_000, 160.0, 0.0,
              bank_account_last4="3456"),
    PayRecord("E4", "Dee", "2026-10", 550_000, 410_000, 160.0, 0.0,
              bank_account_last4="4567"),
]

CURRENT_PAYROLL = [
    PayRecord("E1", "Ana", "2026-11", 500_000, 380_000, 160.0, 0.0,
              bank_account_last4="1234"),
    PayRecord("E2", "Ben", "2026-11", 600_000, 450_000, 160.0, 80.0,
              bank_account_last4="2345"),
    PayRecord("E3", "Cid", "2026-11", 580_000, 430_000, 160.0, 0.0,
              bank_account_last4="3456"),
    PayRecord("E4", "Dee", "2026-11", 550_000, 410_000, 160.0, 0.0,
              status="terminated", bank_account_last4="4567"),
    PayRecord("E5", "Eli", "2026-11", 480_000, 360_000, 160.0, 0.0,
              bank_account_last4=""),
    PayRecord("E6", "Fay", "2026-11", 520_000, 390_000, 160.0, 10.0,
              bank_account_last4="6789"),
]


def main() -> None:
    summary = match_all(INVOICES, POS, RECEIPTS)
    print(f"invoices: {len(INVOICES)}, matched {summary.matched}, "
          f"breaks {summary.breaks}, auto-payable "
          f"${summary.auto_payable_minor / 100:,.2f}")
    for result in summary.results:
        if result.status != "matched":
            print(f"  {result.invoice.invoice_id}: {result.status} — "
                  + "; ".join(result.reasons))
    payroll = check_payroll(CURRENT_PAYROLL, PRIOR_PAYROLL)
    print(f"payroll: {payroll.checked} checked, "
          f"{len(payroll.anomalies)} anomalies, {payroll.held} held, "
          f"{payroll.clean} clean")
    for anomaly in payroll.anomalies:
        print(f"  {anomaly.record.employee_id}: {anomaly.rule} "
              f"({anomaly.severity}) — {anomaly.detail}")


if __name__ == "__main__":
    main()
