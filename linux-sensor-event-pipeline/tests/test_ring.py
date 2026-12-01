"""Tests for the bounded ring buffer."""

import threading
import time

import pytest

from linux_sensor.ring import RingBuffer


def test_put_get_fifo_order():
    ring = RingBuffer(4)
    for i in range(3):
        assert ring.put(i) is True
    ring.close()
    assert [ring.get(), ring.get(), ring.get()] == [0, 1, 2]
    assert ring.get() is None  # closed and drained


def test_full_buffer_drops_newest_and_counts():
    ring = RingBuffer(2)
    assert ring.put("a") is True
    assert ring.put("b") is True
    assert ring.put("c") is False  # dropped
    assert ring.put("d") is False
    assert ring.stats.dropped == 2
    assert ring.stats.enqueued == 2
    ring.close()
    assert ring.get() == "a"
    assert ring.get() == "b"


def test_loss_rate():
    ring = RingBuffer(1)
    ring.put("a")
    ring.put("b")
    assert ring.stats.loss_rate == pytest.approx(0.5)


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        RingBuffer(0)


def test_put_to_closed_raises():
    ring = RingBuffer(2)
    ring.close()
    with pytest.raises(RuntimeError):
        ring.put("x")


def test_concurrent_producer_consumer_no_loss():
    ring = RingBuffer(64)
    received = []

    def consume():
        while True:
            item = ring.get()
            if item is None:
                return
            received.append(item)

    t = threading.Thread(target=consume, daemon=True)
    t.start()
    try:
        # Retry puts: the ring is small and the consumer may lag under
        # load, so a single put can legitimately drop. Retrying models
        # a producer that waits for space instead of dropping.
        for i in range(200):
            while not ring.put(i):
                time.sleep(0.001)
    finally:
        ring.close()
        t.join(timeout=10)
    assert received == list(range(200))
