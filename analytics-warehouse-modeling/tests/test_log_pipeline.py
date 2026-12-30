from src.log_pipeline import run_log_pipeline
def test_clean_and_mart():
    r=run_log_pipeline([{"event_id":"1","ts":"2026-12-30T10:00","product":"search","event_type":"click"},
                        {"event_id":"2","ts":"2026-12-30T11:00","product":"search","event_type":"click"}])
    assert r["mart"]==[{"date":"2026-12-30","product":"search","event_type":"click","events":2}] and r["reconciled"]
def test_quarantine_missing():
    r=run_log_pipeline([{"event_id":"1"}]); assert r["quarantine"][0][1].startswith("missing_")
def test_duplicate():
    row={"event_id":"1","ts":"2026-12-30","product":"p","event_type":"view"}
    r=run_log_pipeline([row,row]); assert len(r["clean"])==1 and r["quarantine"][0][1]=="duplicate_event_id"
def test_non_record():
    r=run_log_pipeline(["bad"]); assert r["quarantine"][0][1]=="not_a_record"
