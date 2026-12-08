from underwriting_monitor.data import Application, generate_book
from underwriting_monitor.fairness import (adverse_impact_ratio,
                                           equal_opportunity_difference,
                                           fairness_report)


def _balanced_book(n_per_group=100):
    book = []
    for sex in ("F", "M"):
        for i in range(n_per_group):
            score = 0.30 + 0.001 * i
            decision = ("approve-standard" if score < 0.45
                        else "approve-rated")
            book.append(Application("31-45", sex, "non-smoker", "<25",
                                    "<100k", score, decision,
                                    claim_first_year=False))
    return book


def test_air_is_one_for_equal_groups():
    book = _balanced_book()
    result = adverse_impact_ratio(book, "sex")
    assert result["air"] == 1.0
    assert result["flag"] == "pass"


def test_air_flags_biased_book():
    book = generate_book(2000, seed=5, biased=True)
    result = adverse_impact_ratio(book, "sex")
    assert result["flag"] == "review"
    assert result["air"] is not None and result["air"] < 0.80


def test_eod_passes_on_balanced_book():
    book = _balanced_book()
    result = equal_opportunity_difference(book, "sex")
    assert result["eod"] == 0.0
    assert result["flag"] == "pass"


def test_eod_flags_biased_book():
    book = generate_book(2000, seed=5, biased=True)
    result = equal_opportunity_difference(book, "sex")
    assert result["flag"] == "review"
    assert result["eod"] > 0.10


def test_small_groups_flagged_not_dropped():
    book = _balanced_book(n_per_group=10)
    result = adverse_impact_ratio(book, "sex")
    assert result["flag"] == "insufficient-data"
    assert result["air"] is None
    assert result["groups"]["F"]["small_sample"] is True


def test_fairness_report_covers_both_attributes():
    book = generate_book(1000, seed=9)
    report = fairness_report(book)
    assert len(report) == 4
    assert {r["attribute"] for r in report} == {"sex", "age_band"}
    assert all("flag" in r for r in report)
