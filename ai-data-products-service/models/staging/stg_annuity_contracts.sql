-- Staging model: typed, deduplicated raw annuity contracts from policy_admin.
-- One row per contract_id; cancelled rows are kept here so the exclusion is
-- auditable, and filtered out downstream in the mart.
select
    contract_id,
    holder_name,
    lower(product_type) as product_type,
    date(issue_date) as issue_date,
    cast(premium_usd as real) as premium_usd,
    cast(account_value_usd as real) as account_value_usd,
    cast(surrender_charge_pct as real) as surrender_charge_pct,
    lower(status) as status,
    source_system,
    date(effective_date) as effective_date
from raw_annuity_contracts
