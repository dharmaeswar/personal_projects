-- Mart: core business metrics — the DIA role's owned metric set
-- (revenue, retention, attribution, pipeline, customer counts, product
-- usage), one row per metric, built from the warehouse facts and marts.
-- Plain ANSI SQL: runs locally on SQLite and in BigQuery with the dataset
-- name swapped in; the dbt {{ ref() }} wiring is resolved by models.py.
-- Retention compares the earliest loaded period's paying accounts with
-- the latest period's; MoM revenue change uses a LAG() window function.
DELETE FROM mart_core_business_metrics;
INSERT INTO mart_core_business_metrics (metric_name, metric_value, unit)
SELECT 'total_recognised_revenue_usd', SUM(amount_usd), 'USD'
FROM {{ ref('fact_revenue') }}
UNION ALL
SELECT 'paying_accounts', COUNT(DISTINCT account_key), 'accounts'
FROM {{ ref('fact_revenue') }}
UNION ALL
SELECT 'open_pipeline_usd', SUM(amount_usd), 'USD'
FROM {{ ref('fact_pipeline') }} WHERE is_open = 1
UNION ALL
SELECT 'win_rate',
       CAST(SUM(is_won) AS REAL) / NULLIF(SUM(is_won) + SUM(is_lost), 0), 'ratio'
FROM {{ ref('fact_pipeline') }}
UNION ALL
SELECT 'active_usage_accounts', COUNT(DISTINCT account_key), 'accounts'
FROM {{ ref('fact_product_usage') }}
UNION ALL
SELECT 'total_usage_tokens', SUM(tokens), 'tokens'
FROM {{ ref('fact_product_usage') }}
UNION ALL
SELECT 'retained_accounts_rate',
       CAST(COUNT(DISTINCT CASE WHEN b.account_key IS NOT NULL
           THEN a.account_key END) AS REAL)
         / NULLIF(COUNT(DISTINCT a.account_key), 0), 'ratio'
FROM (SELECT DISTINCT account_key FROM {{ ref('fact_revenue') }}
      WHERE period = (SELECT MIN(period) FROM {{ ref('fact_revenue') }})) a
LEFT JOIN (SELECT DISTINCT account_key FROM {{ ref('fact_revenue') }}
      WHERE period = (SELECT MAX(period) FROM {{ ref('fact_revenue') }})) b
  ON a.account_key = b.account_key
UNION ALL
SELECT 'revenue_mom_change_pct',
       (total_amount_usd - prev_revenue) * 100.0 / NULLIF(prev_revenue, 0), 'percent'
FROM (SELECT period, total_amount_usd,
             LAG(total_amount_usd) OVER (ORDER BY period) AS prev_revenue
      FROM {{ ref('mart_revenue') }})
WHERE period = (SELECT MAX(period) FROM {{ ref('mart_revenue') }})
UNION ALL
SELECT 'open_pipeline_usd:source:' || source, SUM(f.amount_usd), 'USD'
FROM {{ ref('dim_opportunity') }} d
JOIN {{ ref('fact_pipeline') }} f ON f.opportunity_key = d.opportunity_key
WHERE f.is_open = 1
GROUP BY source;
