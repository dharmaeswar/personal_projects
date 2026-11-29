import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.topic import InMemoryTopic  # noqa: E402


def test_publish_pull_ack():
    topic = InMemoryTopic("t")
    topic.publish({"event_id": "e1"}, ordering_key="SHIP-1")
    msgs = topic.pull(10)
    assert len(msgs) == 1
    assert msgs[0].data["event_id"] == "e1"
    assert topic.ack(msgs[0].ack_id) is True
    assert topic.pending == 0


def test_nack_redelivers_then_dead_letters():
    topic = InMemoryTopic("t")
    topic.publish({"event_id": "e1"}, ordering_key="SHIP-1")
    for _ in range(3):
        msgs = topic.pull(10)
        assert len(msgs) == 1
        assert topic.nack(msgs[0].ack_id) is True
    assert len(topic) == 0
    assert len(topic.dlq) == 1
    assert topic.dlq[0].data["event_id"] == "e1"


def test_ordering_key_preserved():
    topic = InMemoryTopic("t")
    topic.publish({"event_id": "e1"}, ordering_key="SHIP-9")
    msgs = topic.pull(10)
    assert msgs[0].ordering_key == "SHIP-9"


def test_ack_unknown_returns_false():
    topic = InMemoryTopic("t")
    assert topic.ack("nope") is False
    assert topic.nack("nope") is False


def test_pull_respects_max_messages():
    topic = InMemoryTopic("t")
    for i in range(5):
        topic.publish({"event_id": f"e{i}"}, ordering_key="SHIP-1")
    assert len(topic.pull(2)) == 2
    assert len(topic) == 3
