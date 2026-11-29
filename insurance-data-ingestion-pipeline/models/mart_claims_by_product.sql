{{ config(materialized="table") }}
-- dbt mart: claims aggregated by product, for product-level analytics.
select
    product_code,
    count(*) as claim_count,
    sum(claim_amount) as total_claim_amount,
    avg(claim_amount) as avg_claim_amount,
    count(distinct policy_id) as policies_with_claims
from {{ ref('stg_claims') }}
group by product_code
