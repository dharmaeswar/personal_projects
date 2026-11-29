-- Intermediate model: apply contract terms — surrender schedule status and
-- the account-value band (value must sit within 0 and 3x premium).
select
    contract_id,
    holder_name,
    product_type,
    issue_date,
    premium_usd,
    account_value_usd,
    surrender_charge_pct,
    case
        when surrender_charge_pct > 0 then 'in_surrender_period'
        else 'fully_liquid'
    end as liquidity_status,
    case
        when account_value_usd >= 0 and account_value_usd <= 3 * premium_usd
            then 'pass'
        else 'fail'
    end as value_band_check,
    status,
    source_system,
    effective_date
from stg_annuity_contracts
