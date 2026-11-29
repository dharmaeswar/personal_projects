-- mart_claims_experience: claims experience by product, with claims ratio
-- (claims paid / premiums collected). Claims for unknown policies and
-- claims filed before issue never reach this mart: the claim aggregate
-- joins back to staged policies, and the premium aggregate uses only
-- the cleaned intermediate table.
with claim_agg as (
    select pol.product as product,
           count(c.claim_id) as claims_filed,
           sum(case when c.status = 'approved' then 1 else 0 end) as claims_approved,
           coalesce(sum(case when c.status = 'approved' then c.amount else 0 end), 0) as claims_paid
    from {{ ref('stg_policies') }} pol
    left join {{ ref('stg_claims') }} c on c.policy_id = pol.policy_id
    group by pol.product
),
prem_agg as (
    select pol.product as product,
           coalesce(sum(ipm.amount_paid), 0) as premiums_collected
    from {{ ref('int_policy_monthly') }} ipm
    join {{ ref('stg_policies') }} pol on pol.policy_id = ipm.policy_id
    group by pol.product
)
select ca.product as product,
       ca.claims_filed as claims_filed,
       ca.claims_approved as claims_approved,
       ca.claims_paid as claims_paid,
       pa.premiums_collected as premiums_collected,
       case when pa.premiums_collected > 0
            then ca.claims_paid * 1.0 / pa.premiums_collected
            else null end as claims_ratio
from claim_agg ca
join prem_agg pa on pa.product = ca.product
