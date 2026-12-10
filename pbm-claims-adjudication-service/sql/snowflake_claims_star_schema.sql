-- Snowflake-style dimensional model for pharmacy-claims analytics.
-- Member identifiers are stored masked (last 4 only) for HIPAA-safe analytics.
-- Synthetic design artifact; no real member or claim data.

CREATE DATABASE IF NOT EXISTS CLAIMS_ANALYTICS;
CREATE SCHEMA IF NOT EXISTS CLAIMS_ANALYTICS.CORE;

CREATE TABLE IF NOT EXISTS CLAIMS_ANALYTICS.CORE.DIM_MEMBER (
    member_key      NUMBER AUTOINCREMENT PRIMARY KEY,
    member_id_masked VARCHAR(8) NOT NULL,          -- e.g. '****1001'
    coverage_start  DATE NOT NULL,
    coverage_end    DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS CLAIMS_ANALYTICS.CORE.DIM_DRUG (
    drug_key    NUMBER AUTOINCREMENT PRIMARY KEY,
    ndc         VARCHAR(11) NOT NULL UNIQUE,
    drug_name   VARCHAR(120),
    unit_price  NUMBER(10, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS CLAIMS_ANALYTICS.CORE.DIM_DATE (
    date_key    DATE PRIMARY KEY,
    year        NUMBER(4) NOT NULL,
    month       NUMBER(2) NOT NULL,
    day         NUMBER(2) NOT NULL
);

CREATE TABLE IF NOT EXISTS CLAIMS_ANALYTICS.CORE.FACT_CLAIM (
    claim_id     VARCHAR(64) PRIMARY KEY,
    member_key   NUMBER NOT NULL REFERENCES CLAIMS_ANALYTICS.CORE.DIM_MEMBER (member_key),
    drug_key     NUMBER NOT NULL REFERENCES CLAIMS_ANALYTICS.CORE.DIM_DRUG (drug_key),
    fill_date    DATE NOT NULL REFERENCES CLAIMS_ANALYTICS.CORE.DIM_DATE (date_key),
    quantity     NUMBER(6) NOT NULL,
    days_supply  NUMBER(3) NOT NULL,
    amount       NUMBER(12, 2) NOT NULL,
    status       VARCHAR(16) NOT NULL               -- APPROVED / DENIED
);

-- Database-testing checks (run after each load; every query must return 0 rows)
-- 1. Duplicate claim ids
SELECT claim_id, COUNT(*) AS n
FROM CLAIMS_ANALYTICS.CORE.FACT_CLAIM
GROUP BY claim_id
HAVING COUNT(*) > 1;

-- 2. Amount does not equal quantity x unit price
SELECT f.claim_id, f.amount, f.quantity * d.unit_price AS expected
FROM CLAIMS_ANALYTICS.CORE.FACT_CLAIM f
JOIN CLAIMS_ANALYTICS.CORE.DIM_DRUG d ON d.drug_key = f.drug_key
WHERE f.amount <> ROUND(f.quantity * d.unit_price, 2);

-- 3. Fill date outside the member coverage window
SELECT f.claim_id, f.fill_date
FROM CLAIMS_ANALYTICS.CORE.FACT_CLAIM f
JOIN CLAIMS_ANALYTICS.CORE.DIM_MEMBER m ON m.member_key = f.member_key
WHERE f.fill_date < m.coverage_start OR f.fill_date > m.coverage_end;
