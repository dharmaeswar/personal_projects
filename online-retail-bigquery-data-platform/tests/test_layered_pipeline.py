from retail_platform.layered_pipeline import run_layered_pipeline, triage, mask

ROWS=[
 {"sale_id":1,"store_id":"S1","product":" Coffee ","quantity":2,"amount":5.5,"customer_id":"c1"},
 {"sale_id":2,"store_id":"S1","product":"Hoagie","quantity":1,"amount":8.0,"customer_id":"c2"},
 {"sale_id":2,"store_id":"S1","product":"Hoagie","quantity":1,"amount":8.0,"customer_id":"c2"},
 {"sale_id":3,"store_id":"","product":"Tea","quantity":1,"amount":2.0},
 {"sale_id":4,"store_id":"S2","product":"Tea","quantity":0,"amount":2.0},
 {"sale_id":5,"store_id":"S2","product":"Tea","quantity":1,"amount":-1.0},
]
def test_layers_and_quarantine():
    r=run_layered_pipeline(ROWS); assert len(r.raw)==6 and len(r.refined)==2 and len(r.quarantine)==4
def test_product_aggregation():
    r=run_layered_pipeline(ROWS); assert r.product==[{"store_id":"S1","sales":2,"units":3,"revenue":13.5}]
def test_pii_masked_and_normalized():
    r=run_layered_pipeline(ROWS); assert r.refined[0]["product"]=="coffee"
    assert r.refined[0]["customer_hash"]==mask("c1") and "customer_id" not in r.refined[0]
def test_triage_hold_on_high_quarantine():
    t=triage(run_layered_pipeline(ROWS)); assert t["verdict"]=="HOLD" and t["quarantine_rate"]>0.2
def test_triage_promote_clean():
    t=triage(run_layered_pipeline(ROWS[:2])); assert t["verdict"]=="PROMOTE" and t["stores"]==1
def test_empty_input_alerts():
    t=triage(run_layered_pipeline([])); assert t["raw"]==0 and t["alerts"]
