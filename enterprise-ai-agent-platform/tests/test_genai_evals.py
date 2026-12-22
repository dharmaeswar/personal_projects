import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent_platform.genai_evals import (EvalRecord, ModelOption, SemanticCache,
                                        cache_key, evaluate, groundedness,
                                        guardrail_check, p95, route_model)


def rec(**kw):
    base = dict(case_id="c1", answer_claims=["a", "b"],
                supported_claims=["a", "b"], latency_ms=500.0,
                cost_usd=0.01, task_success=True, answer_text="ok")
    base.update(kw)
    return EvalRecord(**base)


def test_groundedness_full():
    assert groundedness(rec()) == 1.0


def test_groundedness_partial():
    assert groundedness(rec(supported_claims=["a"])) == 0.5


def test_groundedness_no_claims_is_safe():
    assert groundedness(rec(answer_claims=[], supported_claims=[])) == 1.0


def test_evaluate_hallucination_rate():
    rep = evaluate([rec(), rec(case_id="c2", supported_claims=[])])
    assert rep.hallucination_rate == 0.5


def test_evaluate_empty_raises():
    try:
        evaluate([])
        assert False
    except ValueError:
        pass


def test_gate_passes_clean():
    assert evaluate([rec() for _ in range(10)]).passes()


def test_gate_fails_on_hallucination():
    rep = evaluate([rec(supported_claims=[]) for _ in range(10)])
    assert not rep.passes()


def test_gate_fails_on_latency_and_cost():
    rep = evaluate([rec(latency_ms=9000.0, cost_usd=1.0)])
    assert not rep.passes()


def test_p95():
    assert p95([float(i) for i in range(1, 101)]) == 95.0
    assert p95([]) == 0.0


def test_guardrail_pii():
    assert "email" in guardrail_check("mail me at a@b.com")
    assert "ssn_like" in guardrail_check("id 123-45-6789")


def test_guardrail_blocked_term_and_clean():
    assert guardrail_check("the secret plan", ("secret",)) == ["blocked:secret"]
    assert guardrail_check("plain answer") == []


def test_guardrail_violation_fails_gate():
    rep = evaluate([rec(answer_text="reach a@b.com")])
    assert rep.guardrail_violations and not rep.passes()


def test_route_model_cheapest_qualifying():
    opts = [ModelOption("big", 0.04, 900, 0.97),
            ModelOption("small", 0.005, 300, 0.92),
            ModelOption("weak", 0.001, 200, 0.70)]
    got = route_model(opts, max_cost=0.05, max_p95_ms=2000, min_quality=0.9)
    assert got.name == "small"


def test_route_model_none_and_cache():
    assert route_model([], max_cost=1, max_p95_ms=1, min_quality=0) is None
    c = SemanticCache(ttl_steps=2)
    c.put("What is churn?", "answer")
    assert c.get("what  is churn") == "answer" and c.hits == 1
    assert cache_key("Hello, World!") == "hello world"
    c.get("x"); c.get("y"); c.get("z")
    assert c.get("what is churn") is None  # expired
