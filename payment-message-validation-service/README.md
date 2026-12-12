# Payment Message Validation & File-Transfer Reconciliation Service

A Python service that parses ISO 20022-style `pain.001` payment-initiation
XML and generic MT-style structured text blocks, validates every field,
and reconciles a file of messages against a ledger extract — the daily
file-transfer validation work behind a Java/Spring payments service.

Built as the role project for the SEI Software Engineer II (Java/SWIFT)
role, Req R0038745, Oaks PA (Nov 27, 2026). Updated Dec 10, 2026 for
the Ramp Software Engineer, International role (Ashby be75224c): a
cross-border rail-routing layer (`paymsg/rails.py`) on top of the
validator — the JD's local/international payments infrastructure shape.
Updated Dec 11, 2026 for the Block Software Engineer, Bank Rails role
(Greenhouse 5509033008, Seattle): a bank-rails origination ledger
(`paymsg/bank_rails.py`) — the send-once, reconciled, accounted-for
money movement behind ACH origination/receiving and account linking.
Updated Dec 12, 2026 for the Visa Sr. SW Engineer (Full Stack) role
(REF089040W, Austin TX): a developer-platform control layer
(`paymsg/devplatform.py`) — the secure API and agentic-AI guardrails
shape behind exposing payment validation to developer clients.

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
5. **Route** — `paymsg.rails.route_payment` decides how a validated
   instruction would travel to its creditor: local rail by country +
   payout currency (SEPA, UK Faster Payments, Mexico SPEI, US ACH),
   correspondent-bank fallback, or a stablecoin corridor when preferred.
   It checks the local identifier each rail demands (IBAN, sort
   code/account, CLABE 3-7-1 checksum, ABA routing checksum, wallet
   shape), converts FX with a spread off mid (Decimal, rounded to the
   payout currency's ISO 4217 minor unit; a missing rate is an error,
   never a silent 1.0), applies the rail cut-off, and lands the value
   date after business-day settlement lag. Fees are illustrative bps.
   No rail, bank, or stablecoin network is contacted; rules are
   simplified shapes, not a compliance source.

6. **Originate** — `paymsg.bank_rails.OriginationLedger` submits
   ACH-shaped credit/debit transfers under idempotency keys (replay
   returns the original receipt; key reuse with a different payload
   conflicts), drives PENDING -> SENT -> SETTLED with bank returns
   (R01/R03/...) and one-time reversals as the failure paths, groups
   transfers into a fixed-width batch file with entry count,
   debit/credit control totals and a routing hash total, reconciles
   the bank acknowledgement back to the batch (missing / unexpected /
   amount-mismatch breaks), and verifies linked accounts by two
   micro-deposit amounts within an attempt limit. Amounts are integer
   cents; the batch shape is simplified, not Nacha-compliant, and no
   bank or payment network is contacted.

## How to run

```bash
python3 -m pytest -q        # 64 tests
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
- `paymsg/rails.py` — rail routing, local-ID checksums, FX, value dates
- `data/` — synthetic sample messages and ledger
- `iac/terraform/main.tf` — declarative sketch of how this validator
  would be containerised and scheduled (never applied to a real account)
- `tests/test_paymsg.py` — 20 tests
- `tests/test_rails.py` — 18 tests
- `paymsg/bank_rails.py` — idempotent origination ledger, batch control totals, ack reconciliation, account-link verification
- `tests/test_bank_rails.py` — 14 tests
- `paymsg/devplatform.py` — developer-platform controls: API keys stored
  only as SHA-256 digests with scopes, expiry and revocation; per-key
  sliding-window rate limiting; an agent tool-call guard (allowlist,
  required scopes, payload caps, prompt-injection and secret-shape
  blocks); a gateway composing auth -> rate limit -> guard -> handler
  with an audit entry per decision; and a labelled-case evaluation
  harness reporting guard pass/fail counts
- `tests/test_devplatform.py` — 12 tests
