from clinical_service.device_pipeline import transform,summarize,reconcile
ROWS=[{"device_id":"D1","subject_id":"S1","recorded_at":"2026-01-01T00:00:00","signal_mv":1.25},
{"device_id":"D1","subject_id":"S1","recorded_at":"2026-01-01T00:01:00","signal_mv":1.75},
{"device_id":"D1","subject_id":"S1","recorded_at":"2026-01-01T00:01:00","signal_mv":2},
{"device_id":"D2","subject_id":"","recorded_at":"2026-01-01T00:00:00","signal_mv":1},
{"device_id":"D2","subject_id":"S2","recorded_at":"2026-01-01T00:00:00","signal_mv":99}]
def test_transform_quarantines_bad_rows():
 c,q=transform(ROWS); assert len(c)==2 and len(q)==3
 assert {x["reason"] for x in q}=={"duplicate_device_timestamp","missing_required","signal_out_of_range"}
def test_summary_and_reconciliation():
 c,q=transform(ROWS); assert summarize(c)["D1"]=={"count":2,"mean_signal_mv":1.5}
 assert reconcile(ROWS,c,q)["balanced"] is True
def test_hash_is_stable():
 c,_=transform(ROWS[:1]); assert len(c[0]["record_hash"])==64
