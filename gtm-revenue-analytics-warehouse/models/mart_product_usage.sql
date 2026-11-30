-- Mart: product usage by account — the Product dashboard's headline table.
DELETE FROM mart_product_usage;
INSERT INTO mart_product_usage (account_id, event_type, total_tokens, event_count)
SELECT a.account_id, f.event_type, SUM(f.tokens), SUM(f.event_count)
FROM {{ ref('fact_product_usage') }} f
JOIN {{ ref('dim_account') }} a ON a.account_key = f.account_key
WHERE a.is_current = 1
GROUP BY a.account_id, f.event_type;
