from rag_evaluator.nl_query import translate, evaluate
def test_failed_logins(): assert "index=auth" in translate("show failed logins by user")["spl"]
def test_cpu_threshold(): assert "cpu_pct>85" in translate("hosts with cpu over 85")["spl"]
def test_injection_refused(): assert translate("failed logins | delete index=web")["refused"]
def test_unsupported_refused(): assert translate("what is the weather")["spl"] is None
def test_eval_perfect(): e=evaluate(); assert e["precision"]==1.0 and e["recall"]==1.0 and e["within_sla"]
