from workbench.agent import Agent, structured_output


def test_value_question_is_grounded_and_cited():
    result = Agent().run("What is the portfolio worth and what is the largest holding?")
    assert result["grounded"] is True
    assert "holdings-2026-q4" in result["citations"]
    assert result["figures"]["total_value_usd"] == 48_600_000
    assert "48.6 million" in result["answer"]


def test_duration_question_reports_rate_sensitivity():
    result = Agent().run("What is the interest rate risk and duration?")
    assert result["grounded"] is True
    assert result["figures"]["modified_duration_years"] == 5.4
    assert result["figures"]["value_change_pct_per_100bp"] == -2.1


def test_rebalance_is_held_for_human_approval():
    agent = Agent()
    result = agent.run("Rebalance NGR back to its target weight.")
    assert result["needs_approval"] is True
    assert len(result["actions"]) == 1
    assert result["actions"][0]["type"] == "rebalance_proposal"
    pending = agent.approvals.list(status="PENDING")
    assert len(pending) == 1
    assert "has not been executed" in result["answer"]


def test_approval_decision_marks_execution():
    agent = Agent()
    agent.run("Rebalance NGR back to its target weight.")
    approval_id = agent.approvals.list(status="PENDING")[0]["id"]
    record = agent.approvals.decide(approval_id, "APPROVED", decided_by="reviewer")
    assert record["status"] == "APPROVED"
    assert record["executed"] is True


def test_trace_covers_all_five_plan_steps():
    result = Agent().run("List the portfolio holdings.")
    steps = [t["step"] for t in result["trace"]]
    assert steps == [
        "Understand the question",
        "Retrieve relevant research",
        "Call portfolio tools",
        "Compose a grounded answer",
        "Validate numbers against sources",
    ]
    assert all(t["status"] == "done" for t in result["trace"])


def test_structured_output_contract():
    result = Agent().run("What is the portfolio worth?")
    out = structured_output(result)
    assert set(out) == {
        "run_id", "answer", "citations", "figures",
        "needs_approval", "grounded", "trace",
    }


def test_uncovered_question_says_so():
    result = Agent().run("What is the weather in Tokyo?")
    assert "do not cover" in result["answer"]
