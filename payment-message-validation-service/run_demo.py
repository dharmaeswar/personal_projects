"""Demo: validate the sample payment files and reconcile them to the ledger.

Usage: python3 run_demo.py
Expects the sample files under data/. Prints the reconciliation report.
"""

import csv
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datetime import datetime  # noqa: E402

from paymsg import (  # noqa: E402
    LedgerRow,
    build_report,
    parse_mt_style,
    parse_pain001,
    reconcile,
    route_payment,
    validate_all,
)


def load_ledger(path: Path) -> list[LedgerRow]:
    rows = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append(LedgerRow(
                reference=row["reference"],
                currency=row["currency"],
                amount=Decimal(row["amount"]),
                value_date=row.get("value_date", ""),
                status=row.get("status", ""),
            ))
    return rows


def main() -> int:
    base = Path(__file__).resolve().parent
    xml_text = (base / "data" / "sample_messages.xml").read_text()
    mt_text = (base / "data" / "sample_messages.mt.txt").read_text()
    messages = parse_pain001(xml_text) + parse_mt_style(mt_text)
    errors = validate_all(messages)
    ledger = load_ledger(base / "data" / "sample_ledger.csv")
    rec = reconcile(messages, ledger)
    report = build_report(rec, errors)
    print(report["text"])
    # Routing demo (synthetic): a USD instruction paid out in MXN via SPEI.
    from paymsg.parse import Message

    decision = route_payment(
        Message(msg_id="DEMO-MX", currency="USD", amount=Decimal("1000.00")),
        "MX", payout_currency="MXN", local_id="002010077777777771",
        fx_rates={("USD", "MXN"): Decimal("17.10")},
        submitted_at=datetime(2026, 12, 7, 10, 0))
    print(f"Route demo: {decision.rail}, accepted={decision.accepted}, "
          f"payout MXN {decision.fx.converted_amount}, "
          f"fee MXN {decision.fee}, value date {decision.value_date}")
    # Expected on the samples: 2 breaks (TX-1003 amount mismatch, TX-9999
    # missing in file) and 1 validation error (TX-1003 bad creditor IBAN).
    return 0 if report["breaks"] == 2 and report["validation_errors"] == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
