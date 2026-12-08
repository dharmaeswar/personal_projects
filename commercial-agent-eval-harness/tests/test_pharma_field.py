"""Tests for the pharma field-engagement module (J&J Commercial DS & AI fit)."""

from agent_eval.pharma_field import (
    EVENT_SCORES,
    PHARMA_CASES,
    WEIGHTS,
    build_hcp_book,
    build_pharma_store,
    evaluate_draft_scenarios,
    evaluate_pharma_suite,
    rank_book,
    recommend_action,
    recommend_channel,
    score_hcp,
)


def _by_id(book):
    return {hcp["hcp_id"]: hcp for hcp in book}


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_book_has_twelve_hcps_with_unique_ids():
    book = build_hcp_book()
    assert len(book) == 12
    assert len({hcp["hcp_id"] for hcp in book}) == 12


def test_book_is_deterministic():
    assert build_hcp_book() == build_hcp_book()


def test_score_formula_for_h001():
    hcp = _by_id(build_hcp_book())["H001"]
    # 0.30*1.0 (new-indication) + 0.25*(12/90) + 0.25*0.85 + 0.20*1.0
    expected = round(0.30 + 0.25 * (12 / 90) + 0.25 * 0.85 + 0.20, 4)
    assert score_hcp(hcp) == expected == 0.7458


def test_event_scores_ordered():
    assert EVENT_SCORES["new-indication"] > EVENT_SCORES["formulary-change"] \
        > EVENT_SCORES["competitor-launch"] > EVENT_SCORES[None]


def test_recency_caps_at_90_days():
    book = _by_id(build_hcp_book())
    assert score_hcp(book["H011"]) == round(
        0.30 * 0.1 + 0.25 * 1.0 + 0.25 * 0.60 + 0.20 * 0.9, 4)


def test_ranking_is_descending_and_h001_on_top():
    ranked = rank_book(build_hcp_book())
    scores = [row["score"] for row in ranked]
    assert scores == sorted(scores, reverse=True)
    assert ranked[0]["hcp_id"] == "H001"
    assert ranked[0]["score"] == 0.7458


def test_rep_visit_for_new_indication_and_formulary_change():
    book = _by_id(build_hcp_book())
    assert recommend_channel(book["H001"]) == "rep-visit"
    assert recommend_channel(book["H002"]) == "rep-visit"


def test_open_medical_question_routes_to_msl():
    book = _by_id(build_hcp_book())
    assert recommend_channel(book["H003"]) == "msl"


def test_long_gap_gets_email_reengagement():
    book = _by_id(build_hcp_book())
    assert recommend_channel(book["H004"]) == "email"
    assert recommend_channel(book["H007"]) == "email"


def test_webinar_for_high_affinity_no_attendance():
    book = _by_id(build_hcp_book())
    assert recommend_channel(book["H005"]) == "webinar"
    assert recommend_channel(book["H009"]) == "webinar"


def test_fallback_is_best_affinity_channel():
    book = _by_id(build_hcp_book())
    assert recommend_channel(book["H006"]) == "email"  # affinity 0.75
    assert recommend_channel(book["H008"]) == "rep-visit"  # affinity 0.65
    assert recommend_channel(book["H012"]) == "msl"  # affinity 0.60


def test_recommend_action_carries_reason():
    row = recommend_action(_by_id(build_hcp_book())["H003"])
    assert row["channel"] == "msl"
    assert "MSL" in row["reason"]


def test_clean_draft_fully_grounded():
    drafts = evaluate_draft_scenarios()
    assert drafts["clean-draft"]["groundedness"] == 1.0
    assert drafts["clean-draft"]["supported"] == 2


def test_stale_draft_flagged_stale_version():
    drafts = evaluate_draft_scenarios()
    verdicts = [v["verdict"] for v in drafts["stale-draft"]["verdicts"]]
    assert verdicts == ["stale-version"]


def test_unsupported_draft_flagged():
    drafts = evaluate_draft_scenarios()
    verdicts = [v["verdict"] for v in drafts["unsupported-draft"]["verdicts"]]
    assert verdicts == ["unsupported"]


def test_restricted_source_denied_to_drafter():
    drafts = evaluate_draft_scenarios()
    verdicts = [v["verdict"] for v in drafts["restricted-draft"]["verdicts"]]
    assert verdicts == ["access-denied"]


def test_store_current_version_is_v2_for_onc_source():
    store = build_pharma_store()
    assert store.current_version("SRC-ONC-101") == 2


def test_eval_suite_passes_all_cases():
    report = evaluate_pharma_suite()
    assert report["passed"] is True
    assert report["passed_cases"] == report["total_cases"] == len(PHARMA_CASES)
    assert report["clean_draft_grounded"] is True
    assert report["ranked"][0]["hcp_id"] == "H001"
