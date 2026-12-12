"""Tests for the payments consulting module (Visa VCA Analyst REF091334W)."""

import pytest

from client_analytics.payments_consulting import (
    SEGMENTS, decompose_volume_change, presentation_outline, segment_summary,
    storyline, synthetic_client_months, validate_rows,
)


@pytest.fixture(scope="module")
def rows():
    valid, exceptions = validate_rows(synthetic_client_months())
    assert exceptions == []
    return valid


def test_seeded_data_shape(rows):
    assert len(rows) == 18  # 3 segments x 6 months
    assert {r["segment"] for r in rows} == set(SEGMENTS)


def test_validation_queues_bad_rows():
    bad = synthetic_client_months()
    bad.append(dict(bad[0]))  # duplicate segment-month
    bad.append({"segment": "debit", "month": "2026-07",
                "active_accounts": -5, "transactions": 10,
                "volume": 100.0, "digital_share": 1.4})
    valid, exceptions = validate_rows(bad)
    assert len(valid) == 18
    assert len(exceptions) == 2


def test_segment_shares_sum_to_one(rows):
    summary = segment_summary(rows)
    assert sum(s["volume_share"] for s in summary.values()) == pytest.approx(1.0)


def test_unit_economics_identity(rows):
    for stats in segment_summary(rows).values():
        assert stats["spend_per_account"] == pytest.approx(
            stats["transactions_per_account"] * stats["average_ticket"],
            rel=1e-9)


def test_all_segments_grow(rows):
    summary = segment_summary(rows)
    assert all(s["growth_pct"] > 0 for s in summary.values())


def test_decomposition_sums_exactly(rows):
    for segment in SEGMENTS:
        result = decompose_volume_change(rows, segment)
        assert result["residual"] == pytest.approx(0.0, abs=1e-9)
        assert result["volume_change_pct"] > 0


def test_storyline_names_top_segment(rows):
    summary = segment_summary(rows)
    top = max(summary, key=lambda s: summary[s]["volume_share"])
    lines = storyline(summary)
    assert top in lines[0]
    assert len(lines) == 5


def test_presentation_outline_has_key_messages(rows):
    slides = presentation_outline(segment_summary(rows))
    assert [s["slide"] for s in slides] == [
        "Executive summary", "Growth themes", "Segment deep dive",
        "Recommendations"]
    assert all(s["key_message"] and s["support"] for s in slides)
