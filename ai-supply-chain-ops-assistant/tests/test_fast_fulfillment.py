from ai_ops.fast_fulfillment import answer, call_tool, score_order_risk, search_runbooks

def test_search_finds_expedite():
    assert search_runbooks("expedite carrier delay sla")[0]["id"] == "expedite"
def test_search_empty():
    assert search_runbooks("zzzz") == []
def test_answer_cites():
    r = answer("split shipment warehouse quantity")
    assert r["citations"] and "split" in r["answer"]
def test_answer_abstains():
    assert answer("quantum banana")["answer"] == "I don't know"
def test_tool_scope_denied():
    assert call_tool("viewer", "create_task", title="x")["ok"] is False
def test_tool_write_ok():
    assert call_tool("operator", "create_task", title="expedite")["result"]["status"] == "draft"
def test_tool_unknown():
    assert call_tool("operator", "nope")["ok"] is False
def test_risk_high_no_stock():
    assert score_order_risk(5, 1, stock_available=False)["risk"] == "high"
def test_risk_high_late():
    assert score_order_risk(1, 3)["risk"] == "high"
def test_risk_medium():
    assert score_order_risk(2, 2)["risk"] == "medium"
def test_risk_low():
    assert score_order_risk(5, 2)["risk"] == "low"
def test_tool_search():
    assert call_tool("viewer", "search_runbooks", query="reroute warehouse")["ok"]
