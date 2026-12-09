# Payment Message Validation & File-Transfer Reconciliation Service

A Python service that parses ISO 20022-style `pain.001` payment-initiation
XML and generic MT-style structured text blocks, validates every field,
and reconciles a file of messages against a ledger extract — the daily
file-transfer validation work behind a Java/Spring payments service.

Built as the role project for the SEI Software Engineer II (Java/SWIFT)
role, Req R0038745, Oaks PA (Nov 27, 2026).

All data is synthetic. This is a generic validator for the *shape* of
payment messages. It is **not** a SWIFT network client, claims no SWIFT
connectivity or certification, and never sends a real payment. SWIFT and
IBM MQ are gaps in the author's record and are not claimed here.

## What it does

1. **Parse** — `paymsg.parse` reads pain.001-style XML (`CdtTrfTxInf`
   transactions) and MT-style `:tag:value` blocks (`:20:`, `:32A:`,
   `:50K:`, `:52A:`, `:57A:`, `:59:`, `:70:`) into one normalised
   `Message` model.
2. **Validate** — `paymsg.validate` checks every field: IBAN checksum
   (ISO 13616 mod-97), BIC format (ISO 9362), ISO 4217 currency code,
   positive `Decimal` amount, real ISO value date, mandatory fields,
   and duplicate message ids within a file. Each failure is a
   plain-language error, never a silent drop.
3. **Reconcile** — `paymsg.reconcile` matches messages to ledger rows on
   reference + currency + amount, and separates the four break types:
   missing in ledger, missing in file, duplicates in file, amount
   mismatches. `control_sum` gives the per-currency file control total.
4. **Report** — `paymsg.report.build_report` returns a dict summary and a
   printable text report listing every break and validation error.

## How to run

```bash
python3 -m pytest -q        # 20 tests
python3 run_demo.py         # validate the samples and print the report
```

Requires Python 3.10+ and pytest (dev only). The service itself uses
only the standard library.

## Demo result (synthetic samples)

5 messages (3 pain.001 + 2 MT-style) reconciled against a 6-row ledger:

- Matched: 4 (80%)
- Amount mismatch: 1 — TX-1003, file USD 500.00 vs ledger USD 450.00
- Missing in file: 1 — TX-9999 (ledger row with no message)
- Validation errors: 1 — TX-1003 creditor IBAN fails the mod-97 check
  (deliberately broken in the sample to exercise validation)

## Layout

- `paymsg/parse.py` — pain.001 XML and MT-style text parsers
- `paymsg/validate.py` — IBAN/BIC/currency/amount/date checks
- `paymsg/reconcile.py` — ledger matching, break types, control sums
- `paymsg/report.py` — text + dict reconciliation report
- `data/` — synthetic sample messages and ledger
- `iac/terraform/main.tf` — declarative sketch of how this validator
  would be containerised and scheduled (never applied to a real account)
- `tests/test_paymsg.py` — 20 tests
