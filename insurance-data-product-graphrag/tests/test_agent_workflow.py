"""Tests for the agentic workflow: structured tool use, groundedness
gate, human-in-the-loop review, refusal, and the run trace."""

from graphrag_product.agent_workflow import (
    AgentWorkflow,
    groundedness_check,
)


def test_regulated_answer_waits_for_human_then_publishes_on_approval():
    wf = AgentWorkflow()
    run = wf.run(
        "Which rider is available only on the Horizon Fixed Indexed Annuity "
        "and what is its annual fee?"
    )
    # A fee figure is regulated: held, never self-published.
    assert run["status"] == "awaiting_review"
    assert run["review"]["required"] is True
    assert run["answer"] is not None
    assert run["groundedness"]["grounded"] is True

    approved = wf.run(
        "Which rider is available only on the Horizon Fixed Indexed Annuity "
        "and what is its annual fee?",
        reviewer=lambda draft: True,
    )
    assert approved["status"] == "published"
    assert approved["review"]["decision"] == "approved"
    assert "0.95" in approved["answer"]


def test_human_rejection_blocks_publishing():
    wf = AgentWorkflow()
    run = wf.run(
        "What is the cap rate on the Horizon Fixed Indexed Annuity?",
        reviewer=lambda draft: False,
    )
    assert run["status"] == "rejected"
    assert run["review"]["decision"] == "rejected"


def test_unknown_product_refuses_without_review():
    wf = AgentWorkflow()
    run = wf.run("What is the surrender charge on the Mars Colony annuity?")
    assert run["status"] == "refused"
    assert run["answer"] is None
    assert run["review"]["required"] is False


def test_tool_calls_are_structured_records():
    wf = AgentWorkflow()
    run = wf.run("What is the freshness SLA for product-master data?")
    assert run["tool_calls"], "expected at least one tool call"
    for call in run["tool_calls"]:
        assert set(call) >= {"tool", "arguments", "status", "result_summary", "citations"}
        assert call["status"] == "ok"
        assert isinstance(call["arguments"], dict)
    tools_used = [c["tool"] for c in run["tool_calls"]]
    assert "ask_data_product" in tools_used
    assert "search_products" in tools_used


def test_groundedness_gate_catches_an_invented_number():
    check = groundedness_check(
        "The rider fee is 9.99 percent per year.",
        ["The rider fee is 0.95 percent of the benefit base per year."],
    )
    assert check["grounded"] is False
    assert "9.99" in check["ungrounded_numbers"]
    assert "0.95" not in check["ungrounded_numbers"]


def test_trace_covers_the_full_loop_in_order():
    wf = AgentWorkflow()
    run = wf.run(
        "What is the cap rate on the Horizon Fixed Indexed Annuity?",
        reviewer=lambda draft: True,
    )
    events = [step["event"] for step in run["trace"]]
    assert events[0] == "question_received"
    assert "plan_ready" in events
    assert "tool_called" in events
    assert "draft_ready" in events
    assert "review_required" in events
    assert events[-1] in {"published", "review_decided"}
    assert [s["step"] for s in run["trace"]] == list(range(1, len(run["trace"]) + 1))
    assert all(s["workflow_version"] == "1.0.0" for s in run["trace"])


def test_non_regulated_graph_backed_answer_publishes_directly():
    # A minimal corpus whose answer carries no fee/charge/percent/dollar
    # figure: grounded, graph-backed, non-regulated -> publishes directly.
    docs = [{
        "doc_id": "annuity-fixed-indexed",
        "title": "Fixed Indexed Annuity Product Guide",
        "source": "product-master",
        "owner": "annuity-product-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "2.3",
        "text": ("The Horizon Fixed Indexed Annuity tracks the S&P 500 index "
                 "with an annual reset and a fixed indexed option."),
    }]
    wf = AgentWorkflow(docs=docs)
    run = wf.run("Which index does the Horizon annuity track?")
    assert run["status"] == "published"
    assert run["review"]["required"] is False
    assert run["groundedness"]["grounded"] is True
    assert "S&P 500" in run["answer"]
