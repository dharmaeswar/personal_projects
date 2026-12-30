# AML Surveillance Data Pipeline

A Core Java ETL pipeline that builds surveillance data models and raises
rule-based AML alerts — built for the TD Bank AML Surveillance Tools
Engineer/Developer role (Req R_1494185, New York, Nov 2026), and extended
Dec 2026 for the KeyBank Financial Crimes – Senior Data Scientist role
(R-34622, Cleveland/Buffalo) with model performance assessment, threshold
sweeps and ongoing-monitoring reporting.

**All data is synthetic and seeded.** No real bank, account, or transaction
data is used, and nothing here is a claim about any real institution or
customer. The detectors are screening rules that queue work for a human
analyst; they do not decide that money laundering happened.

## What it does

Four stages, one code path for the batch feed and the near-real-time
micro-batch feed:

1. **Ingest** (`Transaction`) — parses the upstream bank feed (core banking,
   wire, branch channel) into typed records with exact `BigDecimal` money
   arithmetic.
2. **Data quality** (`DataQuality`) — quarantines bad rows instead of
   silently dropping them: missing amount, non-positive amount, duplicate
   transaction id, wrong field count. Each quarantined row keeps its reason
   so an analyst can fix and re-feed it.
3. **Detectors** (`Detectors`) — rule-based surveillance over clean
   transactions, one alert per account per day per rule:
   - **STRUCTURING** (HIGH): 3+ cash deposits each under the $10,000 CTR
     reporting threshold in one day, totalling $25,000+.
   - **VELOCITY** (MEDIUM): 6+ transactions inside any 60-minute window.
   - **HIGH_RISK_CORRIDOR** (HIGH): 2+ wires to a high-risk jurisdiction
     in one day.
   - **ROUND_AMOUNT** (MEDIUM): 3+ payments of exactly $5,000 in one day.
4. **Surveillance data model** (`SurveillanceModel`) — one account-mart row
   per account: transaction count, total and largest amount, cash-deposit
   count/total, wire count/total, alert count.
5. **Vendor export** (`VendorExport`) — an Actimize-style pipe-delimited
   alert feed, the integration point a vendor surveillance platform would
   consume. This project does not run NICE Actimize itself; it produces the
   feed such a platform ingests.
6. **Model evaluation** (`ModelEvaluation`) — performance assessment of the
   detectors against hand-labelled outcomes, threshold-sensitivity sweeps,
   and ongoing-monitoring counts. See "Model evaluation" below.

## Runs locally, plain JDK only

No Maven, Gradle, Spark cluster, Databricks workspace, or third-party jars.
Java 17+ is the only requirement. The pipeline mirrors how the same logic
maps onto Spark/Databricks: the batch file is the daily batch job, the
second file is the near-real-time micro-batch, and the account mart is the
gold layer a Databricks lakehouse would hold.

```sh
./build.sh   # compiles, runs 80 tests, runs the demo (batch + micro-batch), writes the evaluation report
```

## Demo results (hand-verified)

- `data/transactions_batch1.csv`: 24 rows in, 21 clean, 3 quarantined,
  4 alerts — structuring ACCT-101 ($38,900 over 4 deposits), velocity
  ACCT-102 (8 payments in 46 minutes), high-risk corridor ACCT-103
  ($10,300 over 2 wires), round amounts ACCT-104 (3 x $5,000).
- `data/transactions_batch2.csv` (micro-batch): 10 rows in, 10 clean,
  0 quarantined, 2 alerts — structuring ACCT-106 ($29,400 over 3
  deposits), velocity ACCT-107 (6 payments in 31 minutes).
- Total: 34 rows, 31 clean, 3 quarantined, 6 alerts, 8 accounts in the
  mart. Outputs land in `output/`: `alerts.csv`, `account_mart.csv`,
  `quarantine.csv`, `vendor_actimize_feed.txt`.

## Tests

`src/test/java/aml/AmlPipelineTest.java` — 32 checks, plain JDK
assertions (`java -ea`), no test framework. Every expected value was
hand-computed from the input rows in the test (structuring total $38,900,
corridor total $10,300, round-amount total $15,000, mart totals 600/300),
including the negative cases: 2 deposits raise no structuring alert, a
$10,000 deposit breaks the under-threshold pattern, 5 transactions in an
hour raise no velocity alert.

`src/test/java/aml/ModelEvaluationTest.java` — 48 checks, same plain-JDK
harness: scoring against hand labels (perfect run, a false positive, a
missed alert at a $30,000 structuring threshold, an alert on an unlabelled
cell), both threshold sweeps, label-file parsing, metric edge cases
(0/0 denominators score 0.0), and the monitoring counts.

## Model evaluation

`data/evaluation_labels.csv` hand-labels every account-day in the demo data
for every rule — 8 account-days x 4 rules = 32 cells, 6 expected findings.
Each label was worked out by hand from the input rows (for example,
ACCT-101's four cash deposits of $9,800/$9,500/$9,900/$9,700 on 2026-11-20
total $38,900, so STRUCTURING is labelled 1 there and the other rules 0).
`ModelEvaluation` scores the detectors against those labels and writes the
full report to `output/model_evaluation.txt`.

Results at the default thresholds (verified by `./build.sh`):

- Overall: TP 6, FP 0, FN 0, TN 26 — precision 1.000, recall 1.000, F1 1.000, false-positive rate 0.000.
- Per rule: STRUCTURING 2/2, VELOCITY 2/2, HIGH_RISK_CORRIDOR 1/1, ROUND_AMOUNT 1/1 — no false positives, no misses.
- Structuring-total sweep: $20,000 and $25,000 both raise 6 alerts (recall 1.000); $30,000 and $35,000 raise 5 (ACCT-106's $29,400 structuring case is missed, recall 0.833).
- Velocity-minimum sweep: 5 and 6 transactions both raise 6 alerts (recall 1.000); 7 raises 5 (ACCT-107's 6-in-31-minutes case is missed, recall 0.833).
- Monitoring for the run: 34 rows in, 31 clean, 3 quarantined (rate 0.088), 6 alerts — 1 on 2026-11-20, 2 on 2026-11-21, 1 on 2026-11-22, 2 on 2026-11-23.

Read the sweep honestly: loosening a threshold adds no alert on this small
seeded set, so it shows the cost of tightening (missed true alerts) but
cannot measure false-positive reduction here. These numbers describe the
detectors on synthetic demo data; they are not an estimate of production
performance, and a real deployment would label far more account-days,
including analyst-confirmed false positives, before moving a threshold.

## Honest limits

- No real Spark, Databricks, Hadoop, Kafka, Solace, or NICE Actimize
  runtime here — the code names the equivalents it mirrors and the README
  says so. Do not present this as production surveillance software.
- The high-risk country list (`XX`, `XY`) is a demo list for seeded data.
- Detectors are four fixed rules; there is no machine-learning scorer, no
  workflow engine, and no live vendor integration.
- The labelled evaluation set is small (32 cells, 6 expected findings) and
  the sweep is an illustration of the tuning method, not a production
  tuning study.

## Python financial-crimes scorer (Dec 30, 2026)

Extended for KeyBank Financial Crimes Data Scientist R-43841 (Brooklyn, OH).
`src/financial_crimes_model.py` adds a transparent logistic-style scorer over
synthetic cases (amount, cash ratio, one-hour velocity, corridor risk, prior
alerts), precision/recall/F1/false-positive evaluation, threshold sweeps that
trade false positives against a recall floor, ongoing-monitoring summaries,
CSV loading, and a documentation summary naming the synthetic-data limit.
`tests/test_financial_crimes_model.py` covers it with 15 pytest tests, all
passing Dec 30, 2026. This illustrates model development, performance
assessment, false-positive reduction, documentation, and monitoring method;
it is not AML/BSA/OFAC or fraud production experience, and no real KeyBank
data or regulatory claim is made. Cases are queued for human review only.
