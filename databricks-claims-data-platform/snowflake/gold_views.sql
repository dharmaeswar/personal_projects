-- Snowflake mapping for the Databricks Claims Data Platform
-- Added Dec 8, 2026, for a Business Solutions Developer III role whose JD
-- asks for Snowflake (or a comparable cloud data platform) alongside
-- Databricks, plus Power BI reporting over the gold layer.
--
-- This is production-shaped SQL for the SAME gold tables the local pipeline
-- already publishes (gold_daily, gold_monthly, gold/model_scores). It is
-- validated structurally by tests/test_snowflake_sql.py; it has NOT been
-- executed against a Snowflake account, and no cloud run is claimed.
-- All data stays synthetic and seeded (seed 42); no PHI is involved.
--
-- Load order: create the database/schemas, land the silver cleansed claims,
-- then create the gold tables from silver and the reporting views on top.
-- The gold aggregates below mirror claims_platform/transforms.py exactly:
--   gold_daily   = GROUP BY service_date, plan
--                  (total_paid, claim_count, avg_paid)
--   gold_monthly = GROUP BY service_month, plan, diag_group
--                  (total_paid, claim_count)
--   model_scores = one row per cleansed claim with predicted_paid,
--                  residual, residual_z, model_flag (see claims_platform/ml.py)

CREATE DATABASE IF NOT EXISTS CLAIMS;
CREATE SCHEMA IF NOT EXISTS CLAIMS.BRONZE;
CREATE SCHEMA IF NOT EXISTS CLAIMS.SILVER;
CREATE SCHEMA IF NOT EXISTS CLAIMS.GOLD;

-- Silver: cleansed claims, one row per claim_id (dedup already applied).
CREATE TABLE IF NOT EXISTS CLAIMS.SILVER.CLAIMS_CLEANSED (
    claim_id      VARCHAR(16)  NOT NULL,
    member_id     VARCHAR(16)  NOT NULL,
    service_date  DATE         NOT NULL,
    plan          VARCHAR(32)  NOT NULL,
    diag_group    VARCHAR(64)  NOT NULL,
    billed_amount NUMBER(12,2) NOT NULL,
    adjustment    NUMBER(12,2) NOT NULL,
    paid_amount   NUMBER(12,2) NOT NULL,
    paid_band     VARCHAR(16),
    ingested_at   TIMESTAMP_NTZ NOT NULL,
    PRIMARY KEY (claim_id)
);

-- Quarantine: every row a quality rule caught, with the rule that caught it.
CREATE TABLE IF NOT EXISTS CLAIMS.SILVER.CLAIMS_QUARANTINE (
    claim_id      VARCHAR(16),
    member_id     VARCHAR(16),
    service_date  DATE,
    plan          VARCHAR(32),
    diag_group    VARCHAR(64),
    billed_amount NUMBER(12,2),
    adjustment    NUMBER(12,2),
    paid_amount   NUMBER(12,2),
    quarantine_reason VARCHAR(64) NOT NULL,
    ingested_at   TIMESTAMP_NTZ NOT NULL
);

-- Gold: daily paid totals by service date and plan.
CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.DAILY_PAID (
    service_date DATE        NOT NULL,
    plan         VARCHAR(32) NOT NULL,
    total_paid   NUMBER(14,2) NOT NULL,
    claim_count  NUMBER(10,0) NOT NULL,
    avg_paid     NUMBER(12,2) NOT NULL,
    PRIMARY KEY (service_date, plan)
);

-- Gold: monthly paid totals by service month, plan, and diagnosis group.
CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MONTHLY_PAID (
    service_month VARCHAR(7)  NOT NULL,
    plan          VARCHAR(32) NOT NULL,
    diag_group    VARCHAR(64) NOT NULL,
    total_paid    NUMBER(14,2) NOT NULL,
    claim_count   NUMBER(10,0) NOT NULL,
    PRIMARY KEY (service_month, plan, diag_group)
);

-- Gold: ML scores, one row per cleansed claim.
CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MODEL_SCORES (
    claim_id       VARCHAR(16)  NOT NULL,
    predicted_paid NUMBER(12,2) NOT NULL,
    residual       NUMBER(12,2) NOT NULL,
    residual_z     NUMBER(10,4) NOT NULL,
    model_flag     VARCHAR(16)  NOT NULL,
    PRIMARY KEY (claim_id)
);

-- Gold refresh, re-runnable: rebuild the gold tables from silver.
-- Reconciliation rule (same as the local pipeline): the sum of
-- DAILY_PAID.total_paid must equal the sum of silver paid_amount.
INSERT OVERWRITE INTO CLAIMS.GOLD.DAILY_PAID
SELECT service_date, plan,
       SUM(paid_amount) AS total_paid,
       COUNT(claim_id)  AS claim_count,
       AVG(paid_amount) AS avg_paid
FROM CLAIMS.SILVER.CLAIMS_CLEANSED
GROUP BY service_date, plan;

INSERT OVERWRITE INTO CLAIMS.GOLD.MONTHLY_PAID
SELECT TO_CHAR(service_date, 'YYYY-MM') AS service_month, plan, diag_group,
       SUM(paid_amount) AS total_paid,
       COUNT(claim_id)  AS claim_count
FROM CLAIMS.SILVER.CLAIMS_CLEANSED
GROUP BY service_month, plan, diag_group;

-- Power BI reporting view: daily paid by plan, latest month first.
CREATE OR REPLACE VIEW CLAIMS.GOLD.VW_DAILY_PAID_BY_PLAN AS
SELECT service_date, plan, total_paid, claim_count, avg_paid
FROM CLAIMS.GOLD.DAILY_PAID
ORDER BY service_date DESC, plan;

-- Operations view: quarantine rate by reason, for the monitoring dashboard.
-- Alert rule (same as the local pipeline): quarantine rate over 5% raises
-- an alert; a failed quality step stops the run before gold is published.
CREATE OR REPLACE VIEW CLAIMS.GOLD.VW_QUARANTINE_BY_REASON AS
SELECT quarantine_reason,
       COUNT(*) AS quarantined_rows
FROM CLAIMS.SILVER.CLAIMS_QUARANTINE
GROUP BY quarantine_reason
ORDER BY quarantined_rows DESC;

-- Review-queue view: claims the ML model flagged for human review.
-- A flagged claim goes to a human reviewer; the model never auto-denies,
-- auto-pays, or otherwise decides a claim.
CREATE OR REPLACE VIEW CLAIMS.GOLD.VW_REVIEW_QUEUE AS
SELECT claim_id, predicted_paid, residual, residual_z, model_flag
FROM CLAIMS.GOLD.MODEL_SCORES
WHERE model_flag = 'high_residual'
ORDER BY ABS(residual_z) DESC;
