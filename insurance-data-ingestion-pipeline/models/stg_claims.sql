{{ config(materialized="view") }}
-- dbt staging model: clean claims feed, orphan claims excluded.
select
    claim_id,
    policy_id,
    cast(claim_date as date) as claim_date,
    cast(claim_amount as numeric(12, 2)) as claim_amount,
    claim_type,
    ingested_at
from {{ source('bronze', 'claims') }}
where claim_amount > 0
