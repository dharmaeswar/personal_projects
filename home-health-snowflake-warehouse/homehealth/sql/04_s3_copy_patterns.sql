-- AWS S3 -> Snowflake ingestion pattern (added Dec 17, 2026).
-- Files land in S3 under Hive-style date partitions
-- (visits/dt=YYYY-MM-DD/*.parquet); an external stage + COPY loads them
-- into staging. COPY is idempotent by default in Snowflake: files in
-- the load history are skipped on retry/backfill unless FORCE=TRUE,
-- which this pipeline never sets. The Python LoadManifest in
-- homehealth/s3_patterns.py mirrors that guarantee for local testing.

CREATE STAGE IF NOT EXISTS WH.S3_VISITS_STAGE
    URL = 's3://example-bucket/visits/'
    FILE_FORMAT = (TYPE = PARQUET);

COPY INTO WH.STG_VISITS
FROM @WH.S3_VISITS_STAGE
PATTERN = '.*dt=[0-9]{4}-[0-9]{2}-[0-9]{2}/.*[.]parquet'
MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE
ON_ERROR = 'ABORT_STATEMENT';

-- Clustering: only after query history shows most filters hit the date
-- column (see recommend_clustering); small tables rely on automatic
-- micro-partition pruning instead of paying clustering cost.
-- ALTER TABLE WH.FACT_HOME_VISIT CLUSTER BY (VISIT_DATE);

-- Cost control: smallest warehouse that fits, auto-suspend when idle,
-- separate warehouses per workload instead of one oversized warehouse.
CREATE WAREHOUSE IF NOT EXISTS WH_LOAD_WH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE;
