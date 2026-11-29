{{ config(materialized="view") }}
-- dbt staging model: clean policy feed, one row per policy.
-- Source: bronze.policies (Glue job output). Dedupe handled upstream;
-- this model casts types and renames to the governed naming standard.
select
    policy_id,
    holder_name,
    product_code,
    cast(issue_date as date) as issue_date,
    cast(annual_premium as numeric(12, 2)) as annual_premium,
    cast(face_amount as integer) as face_amount,
    status,
    ingested_at
from {{ source('bronze', 'policies') }}
where annual_premium > 0
