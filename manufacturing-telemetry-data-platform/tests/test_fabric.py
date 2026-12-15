import pytest

from telemetry_platform.fabric import EdgeBuffer, Fabric, subject_matches


def pub(f, machine="press-1", ts=1.0, **kw):
    return f.publish(f"plant.line1.{machine}.telemetry",
                     {"machine_id": machine, "temp_c": 70.0, **kw}, ts)


def test_subject_wildcards():
    assert subject_matches("plant.*.press-1.telemetry",
                           "plant.line1.press-1.telemetry")
    assert subject_matches("plant.>", "plant.line1.press-1.telemetry")
    assert not subject_matches("plant.*.telemetry",
                               "plant.line1.press-1.telemetry")
    assert not subject_matches("plant.line2.>", "plant.line1.x")


def test_durable_consumer_ack_and_lag():
    f = Fabric()
    f.add_consumer("analytics", "plant.>")
    pub(f, ts=1.0); pub(f, ts=2.0); pub(f, machine="press-2", ts=3.0)
    got = f.fetch("analytics")
    assert [m.seq for m in got] == [1, 2, 3]
    f.ack("analytics", 1); f.ack("analytics", 2)
    assert f.lag("analytics") == 1
    assert [m.seq for m in f.fetch("analytics")] == [3]  # redelivery
    assert f.redeliveries("analytics") == 1


def test_retention_expires_oldest():
    f = Fabric(max_messages=3)
    for i in range(5):
        pub(f, ts=float(i))
    assert [m.seq for m in f.messages] == [3, 4, 5]


def test_authorization_and_audit():
    f = Fabric(allowed_publishers=["edge-1"])
    with pytest.raises(PermissionError):
        f.publish("plant.x", {"machine_id": "m"}, 1.0, publisher="rogue")
    f.publish("plant.x", {"machine_id": "m"}, 2.0, publisher="edge-1")
    assert [a["event"] for a in f.audit] == ["publish_denied", "publish"]


def test_payload_contract():
    f = Fabric()
    with pytest.raises(ValueError):
        f.publish("plant.x", {"temp_c": 1}, 1.0)


def test_request_reply_latest_state():
    f = Fabric()
    pub(f, ts=1.0, temp_c=70.0)
    pub(f, ts=2.0, temp_c=75.0)
    assert f.query_state("press-1")["temp_c"] == 75.0
    assert f.query_state("unknown") is None


def test_edge_buffer_offline_replay_in_order():
    f, edge = Fabric(), EdgeBuffer()
    edge.send(f, "plant.a", {"machine_id": "a"}, 1.0, online=False)
    edge.send(f, "plant.b", {"machine_id": "b"}, 2.0, online=False)
    assert f.messages == []
    edge.send(f, "plant.c", {"machine_id": "c"}, 3.0, online=True)
    assert [m.subject for m in f.messages] == ["plant.a", "plant.b",
                                               "plant.c"]


def test_edge_buffer_capacity_drops_counted():
    f, edge = Fabric(), EdgeBuffer(capacity=1)
    edge.send(f, "plant.a", {"machine_id": "a"}, 1.0, online=False)
    edge.send(f, "plant.b", {"machine_id": "b"}, 2.0, online=False)
    assert edge.dropped == 1


def test_metrics_freshness_and_lag():
    f = Fabric()
    f.add_consumer("c1", "plant.>")
    pub(f, ts=10.0)
    m = f.metrics(now=25.0)
    assert m["messages"] == 1 and m["max_age_s"] == 15.0
    assert m["consumers"] == {"c1": 1}
