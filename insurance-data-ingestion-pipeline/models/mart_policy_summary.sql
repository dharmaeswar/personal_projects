{{ config(materialized="table") }}
-- dbt mart: one row per policy, the governed dataset data science and
-- analytics teams query for policy performance and AI features.
select
    policy_id,
    product_code,
    status,
    annual_premium,
    face_amount,
    claim_count,
    total_claim_amount,
    latest_claim_date,
    case
        when total_claim_amount = 0 then 'NO_CLAIMS'
        when total_claim_amount <= face_amount * 0.10 then 'LOW_CLAIMS'
        else 'HIGH_CLAIMS'
    end as claim_band
from {{ ref('int_policy_claims') }}
