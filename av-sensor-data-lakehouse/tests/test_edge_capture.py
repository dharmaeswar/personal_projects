from lakehouse.edge_capture import (
    Frame, OffloadQueue, Package, PrivacyZone, TriggerPolicy,
    build_packages, collection_report, redact,
)


def frames():
    return [
        Frame("camera", 0, 1000, 37.0, -122.0),
        Frame("camera", 4000, 1000, 37.0, -122.0, ("hard_brake",)),
        Frame("lidar", 6000, 2000, 37.0, -122.0),
        Frame("camera", 60000, 1000, 37.0, -122.0),
    ]


def test_trigger_keeps_event_window():
    kept, dropped = TriggerPolicy().select(frames())
    assert [f.ts_ms for f in kept] == [0, 4000, 6000]
    assert dropped == 1


def test_trigger_no_events_drops_all():
    kept, dropped = TriggerPolicy().select([Frame("imu", 0, 10, 0, 0)])
    assert kept == [] and dropped == 1


def test_privacy_redaction():
    zone = PrivacyZone(37.0, -122.0, 0.01)
    kept, n = redact(frames(), [zone])
    assert kept == [] and n == 4
    kept, n = redact(frames(), [PrivacyZone(0, 0, 0.01)])
    assert len(kept) == 4 and n == 0


def test_packages_respect_size_and_seal():
    pkgs = build_packages(frames(), max_bytes=2500)
    assert len(pkgs) == 3
    assert all(p.checksum and p.verify(p.checksum) for p in pkgs)
    assert not pkgs[0].verify("deadbeef")


def test_checksum_deterministic():
    a, b = build_packages(frames(), 100000), build_packages(frames(), 100000)
    assert a[0].checksum == b[0].checksum


def test_offload_budget_and_retry():
    pkgs = build_packages(frames(), max_bytes=2000)
    q = OffloadQueue(budget_bytes_per_round=2000)
    q.enqueue(pkgs)
    r = q.run_round(fail_ids={pkgs[0].package_id})
    assert r["pending"] >= 1 and r["lost"] == 0
    for _ in range(5):
        q.run_round()
    assert q.pending == [] and q.delivered_bytes == 5000


def test_offload_loss_after_max_attempts():
    p = Package("pkg-x", [Frame("camera", 0, 100, 0, 0)])
    p.seal()
    q = OffloadQueue(1000, max_attempts=2)
    q.enqueue([p])
    q.run_round(fail_ids={"pkg-x"})
    r = q.run_round(fail_ids={"pkg-x"})
    assert r["lost"] == 1 and q.pending == []


def test_collection_report():
    r = collection_report(frames(), TriggerPolicy(), [], 2500)
    assert r["input_frames"] == 4 and r["kept_frames"] == 3
    assert r["dropped_routine"] == 1 and r["packages"] >= 1
    assert len(r["checksums"]) == r["packages"]
