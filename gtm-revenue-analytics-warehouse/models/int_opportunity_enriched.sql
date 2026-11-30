-- Intermediate: one enriched row per opportunity, joining the current
-- dimension versions so stage history is preserved and the account
-- segment is the one in force at load time.
DROP TABLE IF EXISTS int_opportunity_enriched;
CREATE TABLE int_opportunity_enriched AS
SELECT
    o.opportunity_id,
    o.account_id,
    a.segment AS account_segment,
    a.industry AS account_industry,
    o.name,
    o.stage,
    o.amount_usd,
    o.created_date,
    o.close_date,
    o.owner,
    o.source,
    CASE WHEN o.stage IN ('Closed Won', 'Closed Lost') THEN 0 ELSE 1 END AS is_open,
    CASE WHEN o.stage = 'Closed Won' THEN 1 ELSE 0 END AS is_won,
    CASE WHEN o.stage = 'Closed Lost' THEN 1 ELSE 0 END AS is_lost
FROM {{ ref('dim_opportunity') }} o
JOIN {{ ref('dim_account') }} a
    ON a.account_id = o.account_id
WHERE o.is_current = 1
  AND a.is_current = 1;
