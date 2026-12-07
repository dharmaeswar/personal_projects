"""Tests for business-question briefs (client_analytics/brief.py)."""

from client_analytics import brief


def _valid():
    # Two months, two channels: Online doubles, Branch falls.
    return [
        {"txn_id": "T1", "account_id": "A1", "month": "2026-05",
         "channel": "Online", "amount": 100.0},
        {"txn_id": "T2", "account_id": "A1", "month": "2026-05",
         "channel": "Branch", "amount": 200.0},
        {"txn_id": "T3", "account_id": "A2", "month": "2026-06",
         "channel": "Online", "amount": 200.0},
        {"txn_id": "T4", "account_id": "A2", "month": "2026-06",
         "channel": "Branch", "amount": 100.0},
    ]


def _maps():
    return {"A1": "C1", "A2": "C2"}, {"C1": "Retail", "C2": "Wealth"}


def _ops():
    return [
        {"month": "2026-05", "event_type": "Dispute", "count": 2,
         "avg_resolution_days": 10.0},
        {"month": "2026-05", "event_type": "Onboarding", "count": 4,
         "avg_resolution_days": 2.0},
    ]


def test_channel_growth_orders_fastest_first():
    growth = brief.channel_growth(_valid())
    assert growth[0]["channel"] == "Online"
    assert growth[0]["change_pct"] == 100.0
    assert growth[1]["channel"] == "Branch"
    assert growth[1]["change_pct"] == -50.0


def test_channel_growth_empty_input():
    assert brief.channel_growth([]) == []


def test_segment_share_sums_to_100():
    account_client, segments = _maps()
    share = brief.segment_share(_valid(), account_client, segments)
    assert abs(sum(s["share_pct"] for s in share) - 100.0) < 0.01
    assert {s["segment"] for s in share} == {"Retail", "Wealth"}
    assert all(s["volume"] == 300.0 for s in share)


def test_segment_share_unknown_account():
    share = brief.segment_share(_valid(), {}, {})
    assert len(share) == 1 and share[0]["segment"] == "UNKNOWN"


def test_slowest_ops_orders_by_resolution_days():
    slow = brief.slowest_ops(_ops())
    assert slow[0]["event_type"] == "Dispute"
    assert slow[0]["avg_resolution_days"] == 10.0
    assert slow[1]["event_type"] == "Onboarding"


def test_build_briefs_returns_three_questions():
    account_client, segments = _maps()
    briefs = brief.build_briefs(_valid(), account_client, segments, _ops())
    assert len(briefs) == 3
    questions = [b["question"] for b in briefs]
    assert "Which channel is growing fastest?" in questions
    assert "Which client segment drives volume?" in questions
    assert "Where are operations delays longest?" in questions


def test_build_briefs_answer_names_winner():
    account_client, segments = _maps()
    briefs = brief.build_briefs(_valid(), account_client, segments, _ops())
    assert "Online" in briefs[0]["answer"]
    assert "Dispute" in briefs[2]["answer"]


def test_build_briefs_empty_input_says_insufficient():
    briefs = brief.build_briefs([], {}, {}, [])
    assert all("Insufficient data" in b["answer"] for b in briefs)


def test_render_markdown_has_question_answer_caveat():
    account_client, segments = _maps()
    rendered = brief.render_markdown(
        brief.build_briefs(_valid(), account_client, segments, _ops())[0])
    assert "Which channel is growing fastest?" in rendered
    assert "**Answer:**" in rendered
    assert "valid transactions only" in rendered


def test_write_briefs_creates_three_files(tmp_path):
    account_client, segments = _maps()
    briefs = brief.build_briefs(_valid(), account_client, segments, _ops())
    written = brief.write_briefs(str(tmp_path), briefs)
    assert written == ["fastest-growing-channel.md",
                       "segment-volume-driver.md",
                       "slowest-operations.md"]
    for name in written:
        text = (tmp_path / name).read_text()
        assert "Answer:" in text and "Evidence" in text
