from ads_etl.buyer_segments import build, seed_events
def test_counts():
    r=build(); assert (r.raw,r.fact,r.quarantined,r.late)==(124,121,3,1)
def test_reconciliation():
    r=build(); assert r.reconciled and r.fact_spend==r.segment_spend
def test_segments_cover_fact():
    r=build(); assert sum(s[2] for s in r.segments)==r.fact and len(r.segments)==4
def test_custom_bad_rows_quarantined():
    r=build([("a","c","s","2026-12-02",1,2,1.0),("b","c","s","2026-12-02",10,1,-1.0)])
    assert r.fact==0 and r.quarantined==2
def test_empty():
    r=build([]); assert r.fact==0 and r.reconciled
