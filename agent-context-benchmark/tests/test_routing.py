from context_bench.routing import DEMO_CASES, evaluate_routing, route


def test_knowledge_question_routes_to_rag_with_tool_call():
    d = route("What is the policy for access?")
    assert d.route == "rag" and not d.fallback
    assert d.tool_call["tool"] == "search_knowledge_base"


def test_numeric_question_routes_to_sql_tool():
    d = route("How many orders per month by region?")
    assert d.route == "sql_tool"
    assert d.tool_call["tool"] == "run_query"


def test_action_request_routes_to_mcp_tool():
    d = route("Create ticket and schedule a restart")
    assert d.route == "mcp_tool"
    assert d.tool_call["tool"] == "execute_action"


def test_greeting_routes_direct_without_tool():
    d = route("Hello, thanks")
    assert d.route == "direct" and d.tool_call is None


def test_unknown_query_falls_back_to_rag():
    d = route("zqx wobble frumious")
    assert d.route == "rag" and d.fallback and d.confidence == 0.0


def test_confidence_is_share_of_signals():
    d = route("What is the policy?")
    assert 0.0 < d.confidence <= 1.0


def test_evaluate_routing_demo_accuracy():
    result = evaluate_routing(DEMO_CASES)
    assert result["n"] == len(DEMO_CASES)
    assert result["accuracy"] == 1.0
    assert result["per_route"]["rag"]["recall"] == 1.0


def test_evaluate_routing_counts_errors():
    result = evaluate_routing([("Hello", "rag"), ("What is the policy?", "rag")])
    assert result["accuracy"] == 0.5
    assert result["confusion"]["rag"]["direct"] == 1
