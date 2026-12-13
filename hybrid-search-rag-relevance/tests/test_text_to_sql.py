import pytest

from hybrid_search.text_to_sql import (
    answer_question, generate_sql, product_metrics, score_prompt_variant,
    seed_db, validate_sql,
)

QUESTIONS = [
    "What is the total balance by product?",
    "Show spending by category",
    "What is the average loan principal?",
    "How many accounts by status?",
    "Show the largest transaction",
]


def test_all_seeded_questions_generate_valid_sql():
    for q in QUESTIONS:
        sql, intent = generate_sql(q)
        assert sql and validate_sql(sql) == []


def test_unsupported_question_refused():
    result = answer_question("Write a poem about banking")
    assert result["status"] == "refused" and result["rows"] == []


def test_balance_by_product_rows():
    result = answer_question(QUESTIONS[0])
    assert result["status"] == "answered"
    assert result["rows"][0][0] == "savings"
    assert result["rows"][0][1] == pytest.approx(25700.0)


def test_spending_by_category_top_is_rent():
    result = answer_question(QUESTIONS[1])
    assert result["rows"][0][0] == "rent"


def test_average_loan_active_only():
    result = answer_question(QUESTIONS[2])
    assert result["rows"][0][0] == pytest.approx(134000.0)


def test_validator_blocks_dml():
    assert validate_sql("DELETE FROM accounts LIMIT 1")


def test_validator_blocks_unlisted_table():
    assert any("allowlisted" in p for p in
               validate_sql("SELECT * FROM secrets LIMIT 1"))


def test_validator_requires_limit():
    assert "missing LIMIT" in validate_sql("SELECT product FROM accounts")


def test_prompt_variants_score_full_on_seeded_set():
    for name in ("plain", "schema_first"):
        score = score_prompt_variant(name, QUESTIONS)
        assert score["rate"] == 1.0


def test_product_metrics():
    events = [{"status": "answered", "helpful": True},
              {"status": "answered", "helpful": False},
              {"status": "refused", "helpful": None}]
    metrics = product_metrics(events)
    assert metrics["questions"] == 3 and metrics["refusals"] == 1
    assert metrics["helpful_rate"] == pytest.approx(0.5)
