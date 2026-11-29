-- stg_premiums: deduplicated premiums, one row per premium_id.
-- Rows with a null policy_id or a negative amount stay in staging so the
-- dbt-style tests can catch them; downstream models filter them out.
select premium_id, policy_id, due_date, paid_date, amount, status
from (
    select premium_id, policy_id, due_date, paid_date, amount, status,
           ingested_at,
           row_number() over (partition by premium_id order by ingested_at desc) as rn
    from {{ source('raw', 'premiums') }}
)
where rn = 1
