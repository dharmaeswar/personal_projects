# Metro 2 Credit-Bureau Data Furnishing Validator

A portfolio project for the SoFi **Senior Analyst, Credit Bureau Data
Furnishing** role (Greenhouse 8228786003). It covers the core of that
job description: the end-to-end furnishing lifecycle for consumer
lending and card products — defining how account data maps to Metro 2,
testing and reconciling what is furnished, investigating exceptions,
and designing pre-submission controls that catch defects before the
file reaches the bureaus.

**All data is synthetic and seeded.** No real furnisher, consumer, or
account data is used, and nothing here is a claim about any real
institution. Field offsets follow the Credit Reporting Resource Guide
(CRRG) Metro 2 base-segment layout (426-character fixed-width record).

## The problem

Every month, account status, balances, payment history and other
attributes must move accurately from servicing systems through Metro 2
files to the consumer reporting agencies. The defects are rarely
abstract policy questions; they are real data conditions — a status
that changed, a payment that reversed, a product that converted, a
servicer release, a portfolio transfer. A furnisher's duties under
FCRA and Regulation V (accuracy and integrity, written policies and
procedures, correction and updating, direct disputes) turn on catching
those conditions before transmission and evidencing the fix.

## What it does

- **Metro 2 parsing** (`metro2/parser.py`) — parses and builds
  426-character base-segment records at the real CRRG field offsets:
  account status, payment rating, 24-month payment history profile,
  date of first delinquency, balances, amounts past due, compliance
  condition and special comment codes, and the rest of the segment.
- **Pre-submission validation rules** (`metro2/rules.py`) — 11
  single-record rules (format, cross-field, date ordering) plus 3
  month-over-month rules: derogatory statuses must carry a date of
  first delinquency, amount past due cannot exceed the balance,
  current accounts carry no past-due amount, DOFD must precede the
  information date, payment-history profiles must shift by exactly one
  month, balances moving more than 50% in a month are flagged, and a
  derogatory status may not clear to current with the DOFD unchanged.
- **Reconciliation** (`metro2/reconcile.py`) — the furnished file is
  reconciled to the servicing system of record, field by field
  (balance, status, DOFD), with accounts missing from either side
  reported as variances.
- **Dispute tracking** (`metro2/disputes.py`) — e-OSCAR-style ACDV/AUD
  log with the FCRA 30-day response deadline, overdue flagging, and
  the correction each closed dispute produced.
- **Defect report** (`metro2/report.py`) — sizes every defect
  (accounts affected, share of the file), separates blocking defects
  that stop transmission from warnings, and renders the evidence
  artifact. `run_furnishing.py` writes `furnishing_report.txt` and
  `defect_report.csv` and exits non-zero while a blocking defect or
  reconciliation variance remains, so it can sit behind a
  pre-transmission gate.

A few defects are planted on purpose across 12 synthetic accounts
(personal loans, student loans, home loans, credit cards) so the
validator has real defects to catch: a derogatory status with no DOFD,
a past-due amount larger than the balance, a current account carrying
a past-due amount, a DOFD after the information date, an invalid
payment-history character, a 140% month-over-month balance jump, a
status that cleared without a DOFD change, and 4 reconciliation
variances — the report honestly shows all 7 defects, 5 blocking and 2
warnings, across 7 of the 12 accounts, plus 1 overdue ACDV dispute.

## How to run

```bash
python -m pytest -q          # test suite
python run_furnishing.py     # writes furnishing_report.txt + defect_report.csv
```

Standard library only; pytest is the only test dependency.

## Files

- `metro2/parser.py` — Metro 2 base-segment parser and record builder
- `metro2/rules.py` — pre-submission validation and month-over-month rules
- `metro2/reconcile.py` — reconciliation to the servicing extract
- `metro2/disputes.py` — ACDV/AUD dispute log, 30-day FCRA deadline
- `metro2/report.py` — defect report, scope/impact sizing, text report
- `metro2/data.py` — seeded synthetic servicing extract and Metro 2 files
- `run_furnishing.py` — entry script (report + CSV, non-zero exit on gate)
- `tests/` — pytest suite (parser, rules, reconciliation, disputes, report)
