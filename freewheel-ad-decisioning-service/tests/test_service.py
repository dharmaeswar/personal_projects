"""Tests for the decision service: spend, caps, logging, summary."""

import json

from ad_decisioning.models import AdRequest, LineItem
from ad_decisioning.service import DecisionService


def _item(item_id, bid, budget=100.0, cap=3, **overrides):
    return LineItem(
        line_item_id=item_id,
        campaign_id=f"C-{item_id}",
        name=item_id,
        cpm_bid=bid,
        daily_budget=budget,
        frequency_cap=cap,
        **overrides,
    )


def _req(rid, user="U-1", **overrides):
    base = dict(request_id=rid, user_id=user, device="ctv", geo="US", genre="sports", hour=20)
    base.update(overrides)
    return AdRequest(**base)


def test_decide_serves_winner_and_books_cost():
    service = DecisionService([_item("LI-1", 25.0)])
    decision = service.decide(_req("R-1"))
    assert decision.line_item_id == "LI-1"
    assert decision.price == 0.025
    assert service.line_items["LI-1"].spent == 0.025


def test_decide_records_unfilled_with_reason():
    service = DecisionService([_item("LI-1", 25.0, devices=frozenset({"mobile"}))])
    decision = service.decide(_req("R-1"))
    assert decision.line_item_id is None
    assert decision.reason == "unfilled:device_mismatch"
    assert decision.price == 0.0


def test_frequency_cap_enforced_across_decisions():
    service = DecisionService([_item("LI-1", 25.0, cap=2)])
    assert service.decide(_req("R-1")).line_item_id == "LI-1"
    assert service.decide(_req("R-2")).line_item_id == "LI-1"
    third = service.decide(_req("R-3"))
    assert third.line_item_id is None
    assert third.reason == "unfilled:frequency_cap"


def test_cap_is_per_user_not_global():
    service = DecisionService([_item("LI-1", 25.0, cap=1)])
    assert service.decide(_req("R-1", user="U-1")).line_item_id == "LI-1"
    assert service.decide(_req("R-2", user="U-2")).line_item_id == "LI-1"


def test_decision_log_is_append_only_jsonl(tmp_path):
    log = tmp_path / "decisions.jsonl"
    service = DecisionService([_item("LI-1", 25.0)], log_path=log)
    service.decide(_req("R-1"))
    service.decide(_req("R-2", geo="CA"))
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["request_id"] == "R-1" and first["line_item_id"] == "LI-1"
    assert json.loads(lines[1])["reason"] == "unfilled:geo_mismatch"


def test_summary_reports_fill_rate_spend_and_wins():
    service = DecisionService([_item("LI-1", 25.0), _item("LI-2", 10.0)])
    service.decide(_req("R-1"))
    service.decide(_req("R-2"))
    service.decide(_req("R-3", geo="CA"))
    summary = service.summary()
    assert summary["requests"] == 3
    assert summary["filled"] == 2
    assert summary["unfilled"] == 1
    assert summary["fill_rate"] == round(2 / 3, 4)
    assert summary["spend"] == 0.05
    assert summary["wins_by_campaign"] == {"C-LI-1": 2}
