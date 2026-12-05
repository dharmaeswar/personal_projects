from bank_rag.payments import (
    MAX_CHARGEBACK_RATE_PCT,
    MIN_AUTHORIZATION_RATE_PCT,
    PaymentsAnalyst,
    PaymentsPlanner,
    PaymentsValidator,
    build_payments_corpus,
    chargeback_rate,
    effective_cost_pct,
    find_merchant,
    run_payments_question,
)

DOCS = build_payments_corpus()


def test_find_merchant():
    assert find_merchant("What is Harbor Lane Outfitters' authorization rate?") == "Harbor Lane Outfitters"
    assert find_merchant("Tell me about the weather.") is None


def test_corpus_has_three_docs_per_merchant():
    assert len(DOCS) == 9
    kinds = sorted(d["kind"] for d in DOCS)
    assert kinds == ["memo", "memo", "memo", "payments", "payments",
                     "payments", "thresholds", "thresholds", "thresholds"]


def test_authorization_rate_harbor_lane():
    result = run_payments_question(
        "What is Harbor Lane Outfitters' authorization rate?")
    assert "96.50%" in result["answer"]
    assert result["computed"]["authorization_rate_pct"] == 96.5
    assert result["validation"]["verdict"] == "PASS"


def test_chargeback_rate_cascade():
    result = run_payments_question(
        "What is Cascade Bistro Group's chargeback rate?")
    assert "1.20%" in result["answer"]
    assert result["computed"]["chargeback_rate_pct"] == 1.2
    assert result["validation"]["verdict"] == "PASS"


def test_effective_cost_northpeak():
    result = run_payments_question(
        "What is Northpeak Travel Co's effective processing cost?")
    assert "2.04%" in result["answer"]
    assert round(result["computed"]["effective_cost_pct"], 2) == 2.04
    assert result["validation"]["verdict"] == "PASS"


def test_threshold_breach_cascade():
    result = run_payments_question(
        "Is Cascade Bistro Group within its chargeback and authorization limits?")
    assert "outside limits" in result["answer"]
    assert result["computed"]["authorization_ok"] is False
    assert result["computed"]["chargeback_ok"] is False
    assert result["validation"]["verdict"] == "PASS"


def test_threshold_within_harbor_lane():
    result = run_payments_question(
        "Is Harbor Lane Outfitters within its thresholds?")
    assert "within limits" in result["answer"]
    assert result["computed"]["authorization_ok"] is True
    assert result["computed"]["chargeback_ok"] is True
    assert result["validation"]["verdict"] == "PASS"


def test_highest_authorization_rate():
    result = run_payments_question("Which merchant has the highest authorization rate?")
    assert "Northpeak Travel Co" in result["answer"]
    assert result["validation"]["verdict"] == "PASS"


def test_memo_question_answers_from_memo():
    result = run_payments_question(
        "What does the memo say about Cascade Bistro Group's settlement lag?")
    assert "two business days" in result["answer"]
    assert result["validation"]["verdict"] == "PASS"


def test_planner_splits_threshold_work():
    plan = PaymentsPlanner().plan(
        "Is Harbor Lane Outfitters within its thresholds?")
    assert "numeric-lookup" in plan["subtasks"]
    assert "threshold-check" in plan["subtasks"]
    assert plan["borrower"] == "Harbor Lane Outfitters"


def test_validator_catches_ungrounded_number():
    from bank_rag.context import build_context
    context = build_context([{
        "doc_id": "Harbor Lane Outfitters|payments",
        "borrower": "Harbor Lane Outfitters",
        "kind": "payments",
        "text": "Harbor Lane Outfitters reported transactions of 48000.",
        "source": "numeric-table",
    }])
    check = PaymentsValidator().validate(
        "Harbor Lane Outfitters authorization rate is 99.99%.",
        context, {}, {"borrower": "Harbor Lane Outfitters"})
    assert check["verdict"] == "FAIL"
    assert any("99.99" in f for f in check["findings"])


def test_rate_helpers():
    figs = {"approved": 46320, "transactions": 48000,
            "chargebacks": 312, "gross_volume": 6.40,
            "interchange_fees": 0.14}
    assert round(chargeback_rate(figs), 2) == 0.65
    assert round(effective_cost_pct(figs), 2) == 2.19
    assert MAX_CHARGEBACK_RATE_PCT == 1.00
    assert MIN_AUTHORIZATION_RATE_PCT == 95.00
