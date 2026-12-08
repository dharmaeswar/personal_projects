import pytest

from underwriting_monitor.data import (Application, approval_rate,
                                       decision_mix, generate_book)


def test_generate_book_size_and_decisions():
    book = generate_book(500, seed=1)
    assert len(book) == 500
    assert {a.decision for a in book} <= {
        "approve-standard", "approve-rated", "decline"}
    assert all(0.01 <= a.risk_score <= 0.99 for a in book)


def test_generate_book_is_seeded():
    a = generate_book(100, seed=42)
    b = generate_book(100, seed=42)
    assert [x.risk_score for x in a] == [x.risk_score for x in b]
    c = generate_book(100, seed=43)
    assert [x.risk_score for x in c] != [x.risk_score for x in a]


def test_higher_risk_applicants_score_higher():
    book = generate_book(2000, seed=2)
    smokers = [a.risk_score for a in book if a.smoking == "smoker"]
    non = [a.risk_score for a in book if a.smoking == "non-smoker"]
    assert sum(smokers) / len(smokers) > sum(non) / len(non) + 0.05


def test_drifted_book_scores_higher():
    ref = generate_book(1000, seed=3)
    cur = generate_book(1000, seed=3, drifted=True)
    ref_mean = sum(a.risk_score for a in ref) / len(ref)
    cur_mean = sum(a.risk_score for a in cur) / len(cur)
    assert cur_mean > ref_mean + 0.03


def test_decision_thresholds_match_scores():
    book = generate_book(500, seed=4)
    for a in book:
        if a.risk_score < 0.45:
            assert a.decision == "approve-standard"
        elif a.risk_score < 0.65:
            assert a.decision == "approve-rated"
        else:
            assert a.decision == "decline"


def test_approval_rate_and_mix():
    book = [
        Application("31-45", "F", "non-smoker", "<25", "<100k", 0.2,
                    "approve-standard"),
        Application("46-60", "M", "smoker", "30+", "500k+", 0.8, "decline"),
    ]
    assert approval_rate(book) == 0.5
    mix = decision_mix(book)
    assert mix == {"approve-standard": 0.5, "approve-rated": 0.0,
                   "decline": 0.5}
    assert approval_rate([]) == 0.0


def test_biased_book_scores_one_sex_higher():
    book = generate_book(2000, seed=5, biased=True)
    f = [a.risk_score for a in book if a.sex == "F"]
    m = [a.risk_score for a in book if a.sex == "M"]
    assert sum(f) / len(f) > sum(m) / len(m) + 0.03
