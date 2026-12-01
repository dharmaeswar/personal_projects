"""Tests for the Kafka-style event log."""

from payments_ai.events import (
    TOPIC_CLAIM_RECEIVED,
    EventLog,
    partition_for_key,
)


def test_publish_assigns_offsets_in_order():
    log = EventLog(num_partitions=1)
    r1 = log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 1})
    r2 = log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 2})
    assert r1.offset == 0 and r2.offset == 1
    assert r1.partition == 0


def test_same_key_same_partition():
    assert partition_for_key("CLM-1", 3) == partition_for_key("CLM-1", 3)


def test_poll_delivers_once_per_group():
    log = EventLog(num_partitions=1)
    log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 1})
    log.publish(TOPIC_CLAIM_RECEIVED, "CLM-2", {"a": 2})
    first = log.poll(TOPIC_CLAIM_RECEIVED, "billing-workers")
    assert len(first) == 2
    second = log.poll(TOPIC_CLAIM_RECEIVED, "billing-workers")
    assert second == []


def test_poll_is_independent_per_group():
    log = EventLog(num_partitions=1)
    log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 1})
    assert len(log.poll(TOPIC_CLAIM_RECEIVED, "group-a")) == 1
    assert len(log.poll(TOPIC_CLAIM_RECEIVED, "group-b")) == 1


def test_poll_respects_max_records():
    log = EventLog(num_partitions=1)
    for i in range(5):
        log.publish(TOPIC_CLAIM_RECEIVED, f"CLM-{i}", {"a": i})
    batch = log.poll(TOPIC_CLAIM_RECEIVED, "g", max_records=2)
    assert len(batch) == 2
    rest = log.poll(TOPIC_CLAIM_RECEIVED, "g", max_records=10)
    assert len(rest) == 3


def test_committed_offset_advances():
    log = EventLog(num_partitions=1)
    log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 1})
    assert log.committed_offset("g", TOPIC_CLAIM_RECEIVED, 0) == 0
    log.poll(TOPIC_CLAIM_RECEIVED, "g")
    assert log.committed_offset("g", TOPIC_CLAIM_RECEIVED, 0) == 1


def test_replay_returns_all_records():
    log = EventLog(num_partitions=3)
    for i in range(4):
        log.publish(TOPIC_CLAIM_RECEIVED, f"CLM-{i}", {"a": i})
    assert len(log.replay(TOPIC_CLAIM_RECEIVED)) == 4
    assert log.topic_size(TOPIC_CLAIM_RECEIVED) == 4


def test_to_jsonl_round_trips():
    import json
    log = EventLog(num_partitions=1)
    log.publish(TOPIC_CLAIM_RECEIVED, "CLM-1", {"a": 1})
    lines = log.to_jsonl(TOPIC_CLAIM_RECEIVED).strip().split("\n")
    assert len(lines) == 1
    assert json.loads(lines[0])["key"] == "CLM-1"
