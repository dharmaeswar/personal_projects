from fde_scoping.foundry_solution import Ontology, ObjectType, ingest, risk_score, InvestigationQueue, report, demo

def test_ontology_required_fields():
    o=Ontology(); o.define(ObjectType("Loan",("id","amount")))
    assert o.add("Loan",{"id":"L1","amount":10})["ok"]
    r=o.add("Loan",{"id":"L2"}); assert not r["ok"] and r["missing"]==["amount"]
def test_ontology_linked_lookup():
    o=Ontology(); o.define(ObjectType("Loan",("id","borrower")))
    o.add("Loan",{"id":"L1","borrower":"B1"}); o.add("Loan",{"id":"L2","borrower":"B1"})
    assert len(o.linked("Loan","borrower","B1"))==2
def test_ingest_quarantines_bad_rows():
    clean,quar=ingest([{"id":"1","amount":5},{"id":"2"},{"id":"3","amount":-1}],("id","amount"))
    assert len(clean)==1 and len(quar)==2 and all(q["_reasons"] for q in quar)
def test_risk_score_rules():
    s,r=risk_score({"amount":150000,"counterparty_risk":"high","docs_complete":False})
    assert s==100 and len(r)==3
    s2,_=risk_score({"amount":100,"docs_complete":True}); assert s2==0
def test_queue_triage_threshold():
    q=InvestigationQueue(threshold=50)
    cases=q.triage([{"id":"A","amount":150000,"counterparty_risk":"high"},{"id":"B","amount":10}])
    assert [c["id"] for c in cases]==["A"]
def test_queue_transitions():
    q=InvestigationQueue(); q.triage([{"id":"A","amount":150000,"counterparty_risk":"high"}])
    assert not q.move("A","RESOLVED"); assert q.move("A","IN_REVIEW"); assert q.move("A","RESOLVED")
    assert not q.move("missing","IN_REVIEW")
def test_report_aggregates():
    clean=[{"amount":100},{"amount":50}]; cases=[{"score":80,"status":"OPEN"}]
    r=report(clean,[{}],cases); assert r["total_amount"]==150; assert r["open_cases"]==1; assert r["avg_case_score"]==80
def test_demo():
    d=demo(); assert d["clean_rows"]==2; assert d["quarantined_rows"]==2
    assert d["open_cases"]==1; assert d["ontology_loans"]==2
