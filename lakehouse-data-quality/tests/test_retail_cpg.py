import pandas as pd
from lakehouse.retail_cpg import cdc_merge, scd2, gold_sell_through, quality_report, access_allowed
def test_cdc_insert_update_delete():
    cur=pd.DataFrame([{"sku":"A","price":2.0},{"sku":"B","price":3.0}])
    ch=pd.DataFrame([{"sku":"A","price":2.5,"op":"U","updated_at":1},{"sku":"B","price":3.0,"op":"D","updated_at":2},{"sku":"C","price":4.0,"op":"I","updated_at":3}])
    out=cdc_merge(cur,ch); assert list(out.sku)==["A","C"] and out.iloc[0].price==2.5
def test_cdc_latest_wins():
    cur=pd.DataFrame([{"sku":"A","price":2.0}])
    ch=pd.DataFrame([{"sku":"A","price":9.0,"op":"U","updated_at":1},{"sku":"A","price":2.5,"op":"U","updated_at":2}])
    assert cdc_merge(cur,ch).iloc[0].price==2.5
def test_scd2_change_and_unchanged():
    ex=pd.DataFrame([{"store_id":1,"region":"NE","effective_from":"2026-01-01","effective_to":None,"is_current":True},{"store_id":2,"region":"S","effective_from":"2026-01-01","effective_to":None,"is_current":True}])
    inc=pd.DataFrame([{"store_id":1,"region":"E"},{"store_id":2,"region":"S"}])
    out=scd2(ex,inc); assert len(out)==3 and out[(out.store_id==1)&out.is_current].iloc[0].region=="E"
def test_gold_and_quality_clean():
    sales=pd.DataFrame([{"week":"2026-W50","store_id":1,"sku":"A","units":10,"price":2.0},{"week":"2026-W50","store_id":2,"sku":"A","units":5,"price":2.0}])
    stores=pd.DataFrame([{"store_id":1,"region":"NE","is_current":True},{"store_id":2,"region":"NE","is_current":True}])
    g=gold_sell_through(sales,stores); assert g.iloc[0].units==15 and g.iloc[0].revenue==30.0
    assert quality_report(sales,g)==[]
def test_quality_flags():
    sales=pd.DataFrame([{"week":"W","store_id":1,"sku":"A","units":-1,"price":2.0},{"week":"W","store_id":1,"sku":"A","units":1,"price":2.0}])
    g=pd.DataFrame([{"revenue":99.0}]); iss=quality_report(sales,g)
    assert "negative_units" in iss and "duplicate_grain" in iss and "gold_reconciliation" in iss
def test_access():
    grants={"analyst":{"gold_sales"},"engineer":{"gold_sales","bronze_erp"}}
    assert access_allowed("analyst","gold_sales",grants)
    assert not access_allowed("analyst","bronze_erp",grants)
