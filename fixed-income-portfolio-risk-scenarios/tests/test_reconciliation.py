from fi_risk.reconciliation import Position, reconcile, completeness_report, asset_class_summary
def P(s,q,pr,a="fixed_income"): return Position(s,q,pr,a)
def test_clean(): assert reconcile([P("A",10,100)],[P("A",10,100)])==[]
def test_qty_break():
    b=reconcile([P("A",10,100)],[P("A",9,100)]); assert b[0]["type"]=="quantity"
def test_price_break():
    b=reconcile([P("A",10,100)],[P("A",10,101)]); assert b[0]["type"]=="price"
def test_missing_both():
    types={x["type"] for x in reconcile([P("A",1,1)],[P("B",1,1)])}
    assert types=={"missing_external","missing_internal"}
def test_stale():
    assert any(x["type"]=="stale_price" for x in reconcile([P("A",1,0)],[P("A",1,0)]))
def test_completeness():
    r=completeness_report([P("A",2,50)],["A","B"])
    assert r["missing"]==["B"] and not r["complete"] and r["total_mv"]==100
def test_summary_weights():
    s=asset_class_summary([P("A",1,75,"equity"),P("B",1,25)])
    assert abs(s["equity"]["weight"]-0.75)<1e-9
