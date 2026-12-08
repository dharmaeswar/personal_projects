"""Tests for conversational metrics and the offline/online gap check."""

from assistant_eval.dataset import build_conversations
from assistant_eval.tasks import offline_online_gap, task_metrics


def _conv(success=True, support=False, retries=0, abandoned=False, multi=False):
    turns = [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}]
    if multi:
        turns += [{"role": "user", "text": "again"}, {"role": "assistant", "text": "done"}]
    return {"human": {"task_success": success}, "support_contact": support,
            "retries": retries, "abandoned": abandoned, "turns": turns}


def test_metrics_all_good():
    rows = [_conv() for _ in range(4)]
    m = task_metrics(rows)
    assert m["task_success_rate"] == 1.0
    assert m["containment_rate"] == 1.0
    assert m["support_deflection_rate"] == 1.0
    assert m["retry_rate"] == 0.0
    assert m["abandonment_rate"] == 0.0


def test_metrics_mixed():
    rows = [_conv(success=True), _conv(success=False, support=True, retries=2, abandoned=True)]
    m = task_metrics(rows)
    assert m["task_success_rate"] == 0.5
    assert m["containment_rate"] == 0.5
    assert m["retry_rate"] == 1.0
    assert m["abandonment_rate"] == 0.5


def test_metrics_empty():
    assert task_metrics([]) == {}


def test_metrics_on_seeded_data():
    m = task_metrics(build_conversations(48))
    assert 0.0 <= m["task_success_rate"] <= 1.0
    assert 0.0 <= m["containment_rate"] <= 1.0
    # Seeded faults (~1 in 3) must show up as retries/abandonment.
    assert m["retry_rate"] > 0.0
    assert m["abandonment_rate"] > 0.0


def test_offline_online_gap_small_when_behaviour_matches():
    convs = [_conv(success=True) for _ in range(4)]
    gap = offline_online_gap([0.9, 0.9, 0.9, 0.9], convs)
    assert gap["gap"] == 0.0


def test_offline_online_gap_large_when_users_struggle():
    convs = [_conv(success=False, retries=1, abandoned=True) for _ in range(4)]
    gap = offline_online_gap([0.9, 0.9, 0.9, 0.9], convs)
    assert gap["gap"] == 1.0
