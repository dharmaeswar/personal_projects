"""Incremental ingest mirroring Databricks Autoloader + Delta Live Tables + Structured Streaming.

Spark / Databricks mapping (each local step names its real equivalent):
  split_into_batches   cloudFiles (Autoloader) incremental file discovery, ordered by arrival
  apply_expectations   DLT expectations: expect_or_drop / expect_or_fail on the silver stream
  apply_watermark      Structured Streaming withWatermark on service_date (event time)
  merge_upsert         Delta MERGE INTO silver keyed on claim_id, latest ingested_at wins
  run_streaming        Databricks Workflows job claims_streaming_job (pipelines/*.json)

Runs locally with pandas; no Spark cluster, no Databricks workspace, no cloud
subscription. Nothing here pretends a cluster run happened. Every pandas step
names the Spark operation it mirrors, so the same logic maps one-to-one onto a
real Databricks job.
"""
import pandas as pd

from claims_platform.transforms import DATE_MAX, DATE_MIN, VALID_DIAG_CODES, dedupe_latest

# DLT expectation names, as they appear in pipelines/claims_dlt.json.
DROP_EXPECTATIONS = (
    "valid_member_id",        # expect_or_drop: member_id not null
    "non_negative_paid",      # expect_or_drop: paid_amount >= 0
    "known_diag_code",        # expect_or_drop: diag_code in the known set
    "service_date_in_range",  # expect_or_drop: service_date within the feed window
    "paid_amount_arithmetic",  # expect_or_drop: paid == billed - adjustment (+/- 0.01)
)
FAIL_EXPECTATION = "claim_id_present"  # expect_or_fail: claim_id not null/empty


def expectation_violation(row):
    """First violated expect_or_drop rule for a row, or None if it passes all."""
    if pd.isna(row["member_id"]):
        return "valid_member_id"
    if row["paid_amount"] < 0:
        return "non_negative_paid"
    if row["diag_code"] not in VALID_DIAG_CODES:
        return "known_diag_code"
    if not (DATE_MIN <= row["service_date"] <= DATE_MAX):
        return "service_date_in_range"
    if abs(row["paid_amount"] - (row["billed_amount"] - row["adjustment"])) > 0.01:
        return "paid_amount_arithmetic"
    return None


def split_into_batches(df, batch_size=25):
    """Micro-batches in arrival order, as Autoloader discovers new files.

    Mirrors: cloudFiles incremental listing ordered by file arrival time.
    Every input row appears in exactly one batch.
    """
    ordered = df.sort_values("ingested_at", kind="stable").reset_index(drop=True)
    return [ordered.iloc[i:i + batch_size].reset_index(drop=True)
            for i in range(0, len(ordered), batch_size)]


def apply_expectations(batch):
    """DLT expectations for one micro-batch.

    Mirrors: a DLT pipeline with expect_or_drop on the five data-quality rules
    and expect_or_fail on claim_id_present. A failed batch lands zero rows:
    in production the pipeline update stops and the batch is reprocessed after
    the source is fixed; here the batch is recorded as failed and the runner
    continues with later batches (resume-after-fix), and the report says so.
    Returns (passed, dropped, failed, report) where dropped rows carry an
    `expectation` column naming the violated rule.
    """
    fail_rows = batch[batch["claim_id"].isna()
                      | (batch["claim_id"].astype(str).str.strip() == "")]
    if len(fail_rows):
        return (batch.iloc[0:0].copy(), batch.iloc[0:0].copy(), True,
                {"failed_expectation": FAIL_EXPECTATION,
                 "failed_rows": int(len(fail_rows))})
    violations = batch.apply(expectation_violation, axis=1)
    dropped = batch[violations.notna()].copy()
    dropped["expectation"] = violations[violations.notna()]
    passed = batch[violations.isna()].copy().reset_index(drop=True)
    return passed, dropped.reset_index(drop=True), False, {
        "dropped_by_expectation": dropped["expectation"].value_counts().to_dict()
        if len(dropped) else {}}


def apply_watermark(df, watermark_days, max_event_time=None):
    """Structured Streaming watermark on service_date (event time).

    Mirrors: .withWatermark("service_date", "<watermark_days> days") — rows
    whose event time is older than (max event time seen - watermark) are late
    and dropped. Returns (on_time, late).
    """
    if df.empty:
        return df.copy(), df.copy()
    current_max = df["service_date"].max() if max_event_time is None else max_event_time
    threshold = current_max - pd.Timedelta(days=watermark_days)
    late = df[df["service_date"] < threshold].copy()
    on_time = df[df["service_date"] >= threshold].copy()
    return on_time.reset_index(drop=True), late.reset_index(drop=True)


def merge_upsert(silver, batch):
    """Delta MERGE INTO silver keyed on claim_id; latest ingested_at wins."""
    if silver is None or silver.empty:
        return dedupe_latest(batch)
    return dedupe_latest(pd.concat([silver, batch], ignore_index=True))


def run_streaming(claims, batch_size=25, watermark_days=120):
    """End-to-end streaming run: batches -> expectations -> watermark -> silver.

    The 120-day default watermark covers the full 2026-09-01 – 2026-11-15 feed
    window, so no clean row is late in the seeded run; late-data handling is
    covered by tests with a small window. Returns (silver, report).
    """
    batches = split_into_batches(claims, batch_size=batch_size)
    silver = pd.DataFrame()
    # Running max event time over rows that PASSED expectations: the seeded
    # feed's future-dated defect rows must not move the watermark.
    max_event_time = pd.Timestamp.min
    dropped_all = []
    failed_batches = []
    late_total = 0
    for i, batch in enumerate(batches):
        passed, dropped, failed, rep = apply_expectations(batch)
        if failed:
            failed_batches.append({"batch": i, "rows": int(len(batch)), **rep})
            continue
        if len(passed):
            max_event_time = max(max_event_time, passed["service_date"].max())
        on_time, late = apply_watermark(passed, watermark_days, max_event_time)
        late_total += len(late)
        dropped_all.append(dropped)
        silver = merge_upsert(silver, on_time)
    dropped = (pd.concat(dropped_all, ignore_index=True)
               if dropped_all else pd.DataFrame())
    total_paid = round(float(silver["paid_amount"].sum()), 2) if len(silver) else 0.0
    report = {
        "raw_rows": int(len(claims)),
        "batches": len(batches),
        "batch_size": batch_size,
        "silver_rows": int(len(silver)),
        "dropped_rows": int(len(dropped)),
        "dropped_by_expectation": (dropped["expectation"].value_counts().to_dict()
                                   if len(dropped) else {}),
        "failed_batches": failed_batches,
        "late_rows_dropped": int(late_total),
        "watermark_days": watermark_days,
        "total_paid": total_paid,
        "unique_claim_ids": int(silver["claim_id"].nunique()) if len(silver) else 0,
        "reconciliation": bool(len(silver) == silver["claim_id"].nunique()),
    }
    return silver, report
