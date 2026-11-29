{{ config(materialized="table") }}
-- dbt intermediate model: policies joined to their claims, one row per
-- policy, with claim counts and totals for feature development.
select
    p.policy_id,
    p.product_code,
    p.status,
    p.annual_premium,
    p.face_amount,
    count(c.claim_id) as claim_count,
    coalesce(sum(c.claim_amount), 0) as total_claim_amount,
    max(c.claim_date) as latest_claim_date
from {{ ref('stg_policies') }} p
left join {{ ref('stg_claims') }} c
    on p.policy_id = c.policy_id
group by
    p.policy_id, p.product_code, p.status,
    p.annual_premium, p.face_amount
