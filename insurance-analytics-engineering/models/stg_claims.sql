-- stg_claims: deduplicated claims, one row per claim_id.
-- Claims for unknown policies and claims filed before issue stay in
-- staging so the tests can catch them; downstream models filter them out.
select claim_id, policy_id, filed_date, amount, status, cause
from (
    select claim_id, policy_id, filed_date, amount, status, cause,
           ingested_at,
           row_number() over (partition by claim_id order by ingested_at desc) as rn
    from {{ source('raw', 'claims') }}
)
where rn = 1
