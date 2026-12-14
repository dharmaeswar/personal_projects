"""Tests for the consumer dispute workflow component (synthetic data)."""

from datetime import date

import pytest

from identity_service.consumer_disputes import (
    ConsumerDisputeService,
    mask_consumer_ref,
)

OPENED = date(2026, 12, 13)


def open_one(service, key="key-1", **overrides):
    args = dict(
        consumer_ref="CONS-9001",
        field_name="balance",
        reason_code="wrong_balance",
        detail="Balance shows 500 but the account was paid in full.",
        opened_on=OPENED,
        idempotency_key=key,
    )
    args.update(overrides)
    return service.open_dispute(**args)


def test_open_dispute_sets_due_date_and_masks_ref():
    service = ConsumerDisputeService()
    dispute = open_one(service)
    assert dispute.status == "open"
    assert dispute.due_on == date(2027, 1, 12)  # 30-day window
    shown = dispute.to_dict(today=OPENED)
    assert shown["consumer_ref"] == "*******01"
    assert shown["overdue"] is False
    assert shown["audit_events"] == 1


def test_idempotent_submission_returns_same_dispute():
    service = ConsumerDisputeService()
    first = open_one(service)
    retry = open_one(service)
    assert retry.dispute_id == first.dispute_id
    assert service.summary(OPENED)["total"] == 1


def test_unknown_reason_and_field_fail_loudly():
    service = ConsumerDisputeService()
    with pytest.raises(ValueError, match="reason_code"):
        open_one(service, key="k2", reason_code="just_because")
    with pytest.raises(ValueError, match="not disputable"):
        open_one(service, key="k3", field_name="credit_score")
    with pytest.raises(ValueError, match="detail"):
        open_one(service, key="k4", detail="  ")


def test_full_lifecycle_open_investigating_resolved():
    service = ConsumerDisputeService()
    dispute = open_one(service)
    service.start_investigation(dispute.dispute_id, date(2026, 12, 15))
    done = service.resolve(
        dispute.dispute_id, date(2026, 12, 20), "Balance corrected to 0."
    )
    assert done.status == "resolved"
    assert done.resolution == "Balance corrected to 0."
    assert [e["event"] for e in done.audit] == [
        "opened",
        "investigating",
        "resolved",
    ]


def test_illegal_transitions_raise():
    service = ConsumerDisputeService()
    dispute = open_one(service)
    with pytest.raises(ValueError, match="cannot move"):
        service.resolve(dispute.dispute_id, OPENED, "skip investigation")
    service.reject(dispute.dispute_id, OPENED, "Duplicate of an open case.")
    with pytest.raises(ValueError, match="cannot move"):
        service.start_investigation(dispute.dispute_id, OPENED)


def test_overdue_only_for_unfinished_disputes():
    service = ConsumerDisputeService()
    stale = open_one(service, key="stale")
    fresh = open_one(service, key="fresh", opened_on=date(2027, 1, 10))
    today = date(2027, 1, 13)
    assert stale.is_overdue(today) is True
    assert fresh.is_overdue(today) is False
    service.start_investigation(stale.dispute_id, today)
    service.resolve(stale.dispute_id, today, "Corrected.")
    assert stale.is_overdue(today) is False


def test_summary_counts_by_status_reason_and_overdue():
    service = ConsumerDisputeService()
    open_one(service, key="a")
    other = open_one(
        service, key="b", field_name="account", reason_code="not_mine"
    )
    service.start_investigation(other.dispute_id, OPENED)
    report = service.summary(date(2027, 2, 1))
    assert report["total"] == 2
    assert report["by_status"] == {"open": 1, "investigating": 1}
    assert report["by_reason"] == {"wrong_balance": 1, "not_mine": 1}
    assert len(report["overdue"]) == 2


def test_mask_and_unknown_dispute():
    assert mask_consumer_ref("AB") == "**"
    assert mask_consumer_ref("CONS-42") == "*****42"
    service = ConsumerDisputeService()
    assert service.get("DSP-nope") is None
    with pytest.raises(KeyError):
        service.start_investigation("DSP-nope", OPENED)
