import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dataflow import broker  # noqa: E402


def test_produce_assigns_offsets_in_order():
    topic = broker.Topic("t", partitions=1)
    assert topic.produce("k1", {"a": 1}) == (0, 0)
    assert topic.produce("k1", {"a": 2}) == (0, 1)
    assert topic.fetch(0, 0) == [(0, {"key": "k1", "value": {"a": 1}}),
                                 (1, {"key": "k1", "value": {"a": 2}})]


def test_same_key_lands_in_same_partition():
    topic = broker.Topic("t", partitions=3)
    p1, _ = topic.produce("PAT-1", {"x": 1})
    p2, _ = topic.produce("PAT-1", {"x": 2})
    assert p1 == p2


def test_consumer_group_lag_and_commit():
    topic = broker.Topic("t", partitions=1)
    group = broker.ConsumerGroup("g")
    assert group.lag("t", 0, topic.end_offset(0)) == 0
    topic.produce("k", {"x": 1})
    topic.produce("k", {"x": 2})
    assert group.lag("t", 0, topic.end_offset(0)) == 2
    group.commit("t", 0, 1)
    assert group.lag("t", 0, topic.end_offset(0)) == 1


def test_consume_all_processes_and_commits():
    topic = broker.Topic("t", partitions=2)
    group = broker.ConsumerGroup("g")
    for i in range(4):
        topic.produce(f"k{i}", {"i": i})
    seen = []
    result = broker.consume_all(topic, group, lambda v: seen.append(v["i"]))
    assert result == {"processed": 4, "dlq": 0}
    assert sorted(seen) == [0, 1, 2, 3]
    assert group.total_lag([topic]) == 0


def test_consume_all_retries_then_dlq():
    topic = broker.Topic("t", partitions=1)
    group = broker.ConsumerGroup("g")
    topic.produce("bad", {"i": 0})
    topic.produce("good", {"i": 1})

    def handler(value):
        if value["i"] == 0:
            raise ValueError("boom")

    result = broker.consume_all(topic, group, handler, max_retries=1)
    assert result == {"processed": 1, "dlq": 1}
    assert len(topic.dlq) == 1
    assert "ValueError" in topic.dlq[0]["reason"]
    assert group.total_lag([topic]) == 0
