import pytest

from metadata_platform.events import MetadataEventLog


def test_append_and_events_for():
    log = MetadataEventLog()
    assert log.append("e1", "object:f1", "instance_applied",
                      {"template": "Contract"}) is True
    assert log.append("e2", "object:f1", "instance_updated",
                      {"template": "Contract"}) is True
    events = log.events_for("object:f1")
    assert [e.event_id for e in events] == ["e1", "e2"]
    assert events[0].seq < events[1].seq


def test_duplicate_event_id_ignored():
    log = MetadataEventLog()
    log.append("e1", "object:f1", "instance_applied", {})
    assert log.append("e1", "object:f1", "instance_applied", {}) is False
    assert len(log.all_events()) == 1


def test_unknown_kind_goes_to_dead_letter():
    log = MetadataEventLog()
    with pytest.raises(ValueError):
        log.append("e1", "object:f1", "mystery_kind", {})
    assert len(log.all_events()) == 0
    assert len(log.dead_letters()) == 1
    assert "mystery_kind" in log.dead_letters()[0].reason


def test_non_dict_payload_goes_to_dead_letter():
    log = MetadataEventLog()
    with pytest.raises(ValueError):
        log.append("e1", "object:f1", "instance_applied", ["not", "a", "dict"])
    assert len(log.dead_letters()) == 1


def test_replay_applies_each_event_once():
    log = MetadataEventLog()
    log.append("e1", "object:f1", "instance_applied", {"n": 1})
    log.append("e2", "object:f1", "instance_updated", {"n": 2})
    seen = []
    applied, failed = log.replay(lambda e: seen.append(e.event_id) or True)
    assert (applied, failed) == (2, 0)
    assert seen == ["e1", "e2"]


def test_replay_counts_handler_failures():
    log = MetadataEventLog()
    log.append("e1", "object:f1", "instance_applied", {})

    def bad_handler(event):
        raise RuntimeError("boom")

    applied, failed = log.replay(bad_handler)
    assert (applied, failed) == (0, 1)
