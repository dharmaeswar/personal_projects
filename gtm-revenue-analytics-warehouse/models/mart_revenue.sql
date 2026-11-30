-- Mart: revenue by month — the Finance dashboard's headline table.
DELETE FROM mart_revenue;
INSERT INTO mart_revenue (period, total_amount_usd, invoice_count, paying_accounts)
SELECT period, SUM(amount_usd), SUM(invoice_count), COUNT(DISTINCT account_key)
FROM {{ ref('fact_revenue') }}
GROUP BY period;
