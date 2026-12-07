"""Tests for the header parser."""
import pytest

from dataplane.packet import build_ethernet_ipv4_tcp, build_ethernet_ipv4_udp
from dataplane.parser import ParseError, parse


def test_tcp_packet_parses_all_headers():
    pkt = parse(build_ethernet_ipv4_tcp(
        "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55",
        "10.0.0.1", "10.0.1.10", 12345, 80, b"hello"))
    assert pkt.dst_mac.hex() == "aabbccddeeff"
    assert pkt.src_ip == bytes([10, 0, 0, 1])
    assert pkt.dst_ip == bytes([10, 0, 1, 10])
    assert pkt.ip_proto == 6
    assert pkt.src_port == 12345
    assert pkt.dst_port == 80
    assert pkt.payload == b"hello"
    assert pkt.ttl == 64


def test_udp_packet_parses_ports_and_payload():
    pkt = parse(build_ethernet_ipv4_udp(
        "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55",
        "10.0.0.1", "10.0.1.10", 53000, 53, b"\x12\x34"))
    assert pkt.ip_proto == 17
    assert pkt.src_port == 53000
    assert pkt.dst_port == 53
    assert pkt.payload == b"\x12\x34"


def test_short_frame_quarantined():
    with pytest.raises(ParseError, match="too short"):
        parse(b"\x00\x01\x02")


def test_non_ipv4_ethertype_quarantined():
    raw = bytearray(build_ethernet_ipv4_tcp(
        "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55",
        "10.0.0.1", "10.0.1.10", 1, 80))
    raw[12:14] = b"\x08\x06"  # ARP ethertype
    with pytest.raises(ParseError, match="unsupported ethertype"):
        parse(bytes(raw))


def test_truncated_ipv4_header_quarantined():
    raw = build_ethernet_ipv4_tcp(
        "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55",
        "10.0.0.1", "10.0.1.10", 1, 80)[:20]
    with pytest.raises(ParseError):
        parse(raw)


def test_bad_ip_version_quarantined():
    raw = bytearray(build_ethernet_ipv4_tcp(
        "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55",
        "10.0.0.1", "10.0.1.10", 1, 80))
    raw[14] = 0x65  # version 6, IHL 5
    with pytest.raises(ParseError, match="not IPv4"):
        parse(bytes(raw))


def test_bad_mac_and_ip_addresses_rejected():
    import pytest as _pytest
    from dataplane.packet import ipv4_bytes, mac_bytes
    with _pytest.raises(ValueError):
        mac_bytes("00:11:22:33:44")
    with _pytest.raises(ValueError):
        ipv4_bytes("10.0.0")
