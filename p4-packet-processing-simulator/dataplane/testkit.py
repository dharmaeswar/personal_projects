"""Test kit: small helpers for writing Python test cases against the
pipeline, the way an SDK test framework would: packet factories, a
one-line run-and-expect helper, and trace assertions.
"""
from __future__ import annotations

from .packet import build_ethernet_ipv4_tcp, build_ethernet_ipv4_udp
from .pipeline import Pipeline


def tcp_packet(src_ip="10.0.0.1", dst_ip="10.0.1.10", src_port=12345,
               dst_port=80, ttl=64, payload=b"GET / HTTP/1.0\r\n\r\n",
               src_mac="00:11:22:33:44:55", dst_mac="aa:bb:cc:dd:ee:ff") -> bytes:
    return build_ethernet_ipv4_tcp(dst_mac, src_mac, src_ip, dst_ip,
                                   src_port, dst_port, payload, ttl)


def udp_packet(src_ip="10.0.0.1", dst_ip="10.0.1.10", src_port=53000,
               dst_port=53, ttl=64, payload=b"\x12\x34\x01\x00",
               src_mac="00:11:22:33:44:55", dst_mac="aa:bb:cc:dd:ee:ff") -> bytes:
    return build_ethernet_ipv4_udp(dst_mac, src_mac, src_ip, dst_ip,
                                   src_port, dst_port, payload, ttl)


def expect_forward(pipeline: Pipeline, raw: bytes, port: int,
                   ingress_port: int = 0) -> None:
    """Run a packet and assert it forwards out of the expected port."""
    pkt = pipeline.process(raw, ingress_port)
    assert not pkt.dropped, f"expected forward, got drop: {pkt.drop_reason} | trace: {pkt.trace}"
    assert pkt.egress_port == port, (
        f"expected egress port {port}, got {pkt.egress_port} | trace: {pkt.trace}")


def expect_drop(pipeline: Pipeline, raw: bytes, reason_part: str,
                ingress_port: int = 0) -> None:
    """Run a packet and assert it is dropped for the expected reason."""
    pkt = pipeline.process(raw, ingress_port)
    assert pkt.dropped, f"expected drop ({reason_part}), packet forwarded to {pkt.egress_port}"
    assert reason_part in pkt.drop_reason, (
        f"expected drop reason containing {reason_part!r}, got {pkt.drop_reason!r}")


def expect_trace(pipeline: Pipeline, raw: bytes, stage: str,
                 ingress_port: int = 0) -> str:
    """Run a packet and return the trace line for one pipeline stage."""
    pkt = pipeline.process(raw, ingress_port)
    for line in pkt.trace:
        if line.startswith(stage + ":"):
            return line
    raise AssertionError(f"no trace line for stage {stage!r}: {pkt.trace}")
