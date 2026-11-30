"""Tests for the developer feedback loop (sdlc_agents/feedback.py)."""

import pytest

from sdlc_agents.feedback import Feedback, FeedbackLog, feedback_markdown


def make_log() -> FeedbackLog:
    log = FeedbackLog()
    log.record(Feedback("SDLC-101", "codegen", "accepted", tool="copilot",
                        rating=5, tags=["clean-patch"]))
    log.record(Feedback("SDLC-101", "review", "accepted", tool="copilot",
                        rating=4, tags=["caught-real-issue"]))
    log.record(Feedback("SDLC-102", "codegen", "edited", tool="claude-code",
                        rating=3, note="fixed import by hand",
                        tags=["wrong-import", "needs-test"]))
    log.record(Feedback("SDLC-102", "testgen", "rejected", tool="cursor",
                        rating=2, note="generated tests did not run",
                        tags=["needs-test"]))
    log.record(Feedback("SDLC-103", "codegen", "accepted", tool="claude-code",
                        rating=5, tags=["clean-patch"]))
    return log


def test_rejects_bad_outcome():
    with pytest.raises(ValueError):
        Feedback("SDLC-101", "codegen", "ignored")


def test_rejects_empty_ticket_or_stage():
    with pytest.raises(ValueError):
        Feedback("", "codegen", "accepted")
    with pytest.raises(ValueError):
        Feedback("SDLC-101", "  ", "accepted")


def test_rejects_rating_out_of_range():
    with pytest.raises(ValueError):
        Feedback("SDLC-101", "codegen", "accepted", rating=0)
    with pytest.raises(ValueError):
        Feedback("SDLC-101", "codegen", "accepted", rating=6)


def test_tags_normalised_and_empty_tags_dropped():
    fb = Feedback("SDLC-101", "codegen", "edited",
                  tags=[" Wrong-Import ", "", "needs-test"])
    assert fb.tags == ["wrong-import", "needs-test"]


def test_acceptance_rate_overall_and_per_stage():
    log = make_log()
    assert log.acceptance_rate() == 0.6  # 3 of 5 accepted
    assert log.acceptance_rate("codegen") == round(2 / 3, 3)
    assert log.acceptance_rate("testgen") == 0.0
    assert log.acceptance_rate("release") == 0.0  # no records: 0, not an error


def test_outcome_counts_include_zero_outcomes():
    log = make_log()
    assert log.outcome_counts() == {"accepted": 3, "edited": 1, "rejected": 1}
    assert log.outcome_counts("review") == {"accepted": 1, "edited": 0, "rejected": 0}


def test_average_rating_none_when_no_ratings():
    log = FeedbackLog()
    log.record(Feedback("SDLC-101", "codegen", "accepted"))
    assert log.average_rating() is None
    assert make_log().average_rating() == 3.8


def test_lessons_learned_only_recurring_tags():
    log = make_log()
    lessons = log.lessons_learned()
    tags = {lesson["tag"]: lesson for lesson in lessons}
    # clean-patch and needs-test each appear twice; one-off tags are excluded.
    assert set(tags) == {"clean-patch", "needs-test"}
    assert tags["needs-test"]["occurrences"] == 2
    assert tags["needs-test"]["stages"] == ["codegen", "testgen"]
    assert tags["clean-patch"]["stages"] == ["codegen"]


def test_lessons_learned_threshold_is_configurable():
    log = make_log()
    assert len(log.lessons_learned(min_occurrences=1)) == 4
    assert log.lessons_learned(min_occurrences=3) == []


def test_summary_shape():
    summary = make_log().summary()
    assert summary["total_feedback"] == 5
    assert summary["acceptance_rate"] == 0.6
    assert summary["acceptance_rate_by_stage"]["codegen"] == round(2 / 3, 3)
    assert len(summary["lessons_learned"]) == 2


def test_feedback_markdown_reports_lessons_and_empty_state():
    md = feedback_markdown(make_log())
    assert "acceptance rate 60%" in md
    assert "needs-test — seen 2x" in md
    empty_md = feedback_markdown(FeedbackLog())
    assert "No tag has recurred yet" in empty_md
    assert "Feedback records: 0" in empty_md
