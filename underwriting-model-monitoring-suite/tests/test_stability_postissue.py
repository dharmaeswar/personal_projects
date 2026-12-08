from underwriting_monitor.data import Application, generate_book
from underwriting_monitor.postissue import (actual_to_expected,
                                            early_claim_rate,
                                            expected_claims,
                                            lapse_by_decision)
from underwriting_monitor.stability import (decision_mix_stability,
                                            override_rate, score_stability)


def _book(scores, decisions=None):
    decisions = decisions or ["approve-standard"] * len(scores)
    return [Application("31-45", "F", "non-smoker", "<25", "<100k", s, d)
            for s, d in zip(scores, decisions)]


def test_score_stability_identical_books_pass():
    book = _book([0.3, 0.4, 0.5, 0.35])
    result = score_stability(book, book)
    assert result["mean_shift"] == 0.0
    assert result["flag"] == "pass"


def test_score_stability_flags_large_shift():
    ref = _book([0.3] * 50)
    cur = _book([0.5] * 50)
    result = score_stability(ref, cur)
    assert result["mean_shift"] == 0.2
    assert result["flag"] == "watch"


def test_decision_mix_stability_flags_shift():
    ref = _book([0.2] * 100, ["approve-standard"] * 100)
    cur = _book([0.8] * 100, ["decline"] * 100)
    result = decision_mix_stability(ref, cur)
    assert result["worst_shift"] == 1.0
    assert result["flag"] == "watch"


def test_override_rate_threshold():
    book = _book([0.3] * 100)
    for a in book[:10]:
        a.overridden = True
    result = override_rate(book)
    assert result["override_rate"] == 0.10
    assert result["flag"] == "watch"
    assert override_rate(_book([0.3] * 100))["flag"] == "pass"
    assert override_rate([])["override_rate"] == 0.0


def test_expected_claims_scales_with_risk():
    book = _book([0.4] * 100)
    assert expected_claims(book) == 2.0
    assert expected_claims(_book([0.8] * 100)) == 4.0


def test_actual_to_expected_pass_and_review():
    # 2 observed claims vs 2.0 expected -> A/E 1.0, pass.
    book = _book([0.4] * 100)
    book[0].claim_first_year = True
    book[1].claim_first_year = True
    result = actual_to_expected(book)
    assert result["ae_ratio"] == 1.0
    assert result["flag"] == "pass"
    # 0 observed vs 2.0 expected -> A/E 0.0, review.
    book2 = _book([0.4] * 100)
    assert actual_to_expected(book2)["flag"] == "review"


def test_lapse_by_decision_and_early_claim_rate():
    book = generate_book(1000, seed=11)
    lapse = lapse_by_decision(book)
    assert "approve-standard" in lapse
    assert all(0.0 <= v["lapse_rate"] <= 1.0 for v in lapse.values())
    ecr = early_claim_rate(book)
    assert 0.0 <= ecr["overall"] <= 1.0
    assert set(ecr["by_decision"]) <= {
        "approve-standard", "approve-rated"}
