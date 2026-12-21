from lakehouse.retail_store import validate_sales, gold_daily_store, reconcile, governed_query
ROWS=[
 {"sale_id":1,"date":"2026-12-20","store_id":"NASH1","quantity":2,"unit_price":5.0,"total":10.0},
 {"sale_id":2,"date":"2026-12-20","store_id":"NASH1","quantity":1,"unit_price":7.5,"total":7.5},
 {"sale_id":2,"date":"2026-12-20","store_id":"NASH1","quantity":1,"unit_price":7.5,"total":7.5},
 {"sale_id":3,"date":"2026-12-20","store_id":"","quantity":1,"unit_price":5.0,"total":5.0},
 {"sale_id":4,"date":"2026-12-20","store_id":"NASH2","quantity":0,"unit_price":5.0,"total":0.0},
 {"sale_id":5,"date":"2026-12-20","store_id":"NASH2","quantity":1,"unit_price":5.0,"total":9.0},
]
def test_quarantine():
    clean,q=validate_sales(ROWS); assert len(clean)==2 and len(q)==4
def test_gold_reconcile():
    clean,_=validate_sales(ROWS); gold=gold_daily_store(clean)
    assert gold[0]["revenue"]==17.5 and reconcile(clean,gold)["match"]
def test_governed_query():
    clean,_=validate_sales(ROWS); gold=gold_daily_store(clean)
    assert governed_query(gold,"NASH1")["total_revenue"]==17.5
    assert governed_query(gold,"NONE")["total_revenue"]==0.0
