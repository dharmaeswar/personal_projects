"""Tests for the retrieval-grounded Q&A over the leadership report."""

from demand_forecast.rag_qa import (
    ReportIndex,
    answer_question,
    split_passages,
)

REPORT = (
    "NETWORK SHIPMENT DEMAND FORECAST — LEADERSHIP SUMMARY\n\n"
    "Descriptive: 1,093 hub-days analysed, 34,296,133 shipments in total. "
    "Peak day: MEM 2025-12-16 with 97,223 shipments.\n\n"
    "Predictive (rolling-origin backtest, 2 folds):\n"
    "  - ensemble: MAPE 15.97%, RMSE 9,354 shipments (n=84)\n"
    "  - ridge: MAPE 17.54%, RMSE 9,349 shipments (n=84)\n\n"
    "Best model: ensemble at 15.97% MAPE. Forecast covers 2026-01-01 to "
    "2026-01-14 across 3 hubs.\n\n"
    "Prescriptive: 14 of 42 forecast hub-days need extra staffing. "
    "Worst shortfall: MEM 2026-01-13 (4.2 hours short).\n\n"
    "Method: disparate sources joined per hub-day; bad rows quarantined, "
    "never silently dropped."
)


def test_split_passages_numbers_nonempty_paragraphs():
    passages = split_passages(REPORT)
    assert len(passages) == 6
    assert [p.number for p in passages] == [1, 2, 3, 4, 5, 6]
    assert all(p.text for p in passages)


def test_search_finds_best_model_passage():
    passages = split_passages(REPORT)
    hits = ReportIndex(passages).search("which model has the lowest MAPE", top_k=2)
    assert hits
    assert "ensemble" in hits[0][0].text
    assert "15.97%" in hits[0][0].text


def test_search_finds_staffing_shortfall_passage():
    passages = split_passages(REPORT)
    hits = ReportIndex(passages).search("how many hub-days need extra staffing", top_k=1)
    assert hits
    assert "14 of 42" in hits[0][0].text


def test_answer_quotes_passage_with_number_and_score():
    answer = answer_question(REPORT, "what was the peak day")
    assert answer.found
    text = answer.text()
    assert "97,223" in text
    assert "[2]" in text  # the descriptive passage is passage 2


def test_answer_says_not_covered_instead_of_guessing():
    answer = answer_question(REPORT, "what is the price of diesel next month")
    assert not answer.found
    assert "No passage" in answer.text()


def test_empty_report_has_no_answer():
    answer = answer_question("", "which model is best")
    assert not answer.found


def test_empty_question_has_no_answer():
    answer = answer_question(REPORT, "   ")
    assert not answer.found
