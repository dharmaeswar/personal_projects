-- Mart: pipeline by stage — the GTM dashboard's headline table.
DELETE FROM mart_pipeline;
INSERT INTO mart_pipeline (stage, opportunity_count, total_amount_usd, avg_amount_usd)
SELECT stage, COUNT(*), SUM(amount_usd), AVG(amount_usd)
FROM {{ ref('int_opportunity_enriched') }}
GROUP BY stage;
