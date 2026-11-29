-- stg_policies: deduplicated policies, latest ingested copy per policy_id.
select policy_id, holder_id, agent_id, product, issue_date, face_amount,
       annual_premium, status, status_date
from (
    select policy_id, holder_id, agent_id, product, issue_date, face_amount,
           annual_premium, status, status_date, ingested_at,
           row_number() over (partition by policy_id order by ingested_at desc) as rn
    from {{ source('raw', 'policies') }}
)
where rn = 1
