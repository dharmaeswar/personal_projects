-- Mart model: the governed annuity-contracts data product.
-- Only active/matured contracts that pass the value band are served;
-- cancelled rows are excluded here and recorded as lineage exceptions.
select
    contract_id,
    holder_name,
    product_type,
    issue_date,
    premium_usd,
    account_value_usd,
    surrender_charge_pct,
    liquidity_status,
    status,
    source_system,
    effective_date,
    'mart_annuity_data_product' as model_name,
    'v1.2.0' as model_version
from int_contract_terms
where status in ('active', 'matured')
  and value_band_check = 'pass'
