from src.fulfillment_semantic import build_mart,evaluate_answer,METRICS
ROWS=[{"center":"CFC1","day":"2026-12-15","orders":100,"on_time":95,"units":240,"cost":500},
{"center":"CFC1","day":"2026-12-15","orders":100,"on_time":93,"units":260,"cost":540},
{"center":"","day":"x","orders":1,"on_time":1,"units":1,"cost":1}]
def test_mart():
 m,b=build_mart(ROWS); assert len(m)==1 and len(b)==1
 assert m[0]["units_shipped"]==500 and m[0]["on_time_rate"]==0.94 and m[0]["cost_per_order"]==5.2
def test_eval():
 m,_=build_mart(ROWS); assert evaluate_answer(m,"CFC1","on_time_rate",0.94)["ok"]
 assert not evaluate_answer(m,"CFC1","on_time_rate",0.99)["ok"]
def test_unknown(): assert not evaluate_answer([],"CFC1","nope",1)["ok"] and "units_shipped" in METRICS
