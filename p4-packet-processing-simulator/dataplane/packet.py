"""Packet model: Ethernet / IPv4 / TCP-UDP headers over raw bytes.

A small, honest model of the headers a P4 data-plane program parses.
Everything is synthetic and built in code; nothing here touches a real
device, a real P4 compiler, or real network traffic.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field


def mac_bytes(text: str) -> bytes:
    parts = text.split(":")
    if len(parts) != 6:
        raise ValueError(f"bad MAC address: {text!r}")
    return bytes(int(p, 16) for p in parts)


def mac_text(raw: bytes) -> str:
    return ":".join(f"{b:02x}" for b in raw)


def ipv4_bytes(text: str) -> bytes:
    parts = text.split(".")
    if len(parts) != 4:
        raise ValueError(f"bad IPv4 address: {text!r}")
    return bytes(int(p) for p in parts)


def ipv4_text(raw: bytes) -> str:
    return ".".join(str(b) for b in raw)


@dataclass
class Packet:
    """A parsed packet plus the metadata the pipeline carries with it."""

    raw: bytes
    dst_mac: bytes = b""
    src_mac: bytes = b""
    ethertype: int = 0
    src_ip: bytes = b""
    dst_ip: bytes = b""
    ip_proto: int = 0
    ttl: int = 0
    src_port: int = 0
    dst_port: int = 0
    payload: bytes = b""
    # Pipeline metadata, filled in as the packet moves through stages.
    ingress_port: int = 0
    egress_port: int = -1
    dropped: bool = False
    drop_reason: str = ""
    trace: list = field(default_factory=list)

    def note(self, stage: str, detail: str) -> None:
        self.trace.append(f"{stage}: {detail}")

    def drop(self, reason: str) -> None:
        self.dropped = True
        self.drop_reason = reason
        self.note("drop", reason)


def build_ethernet_ipv4_tcp(dst_mac: str, src_mac: str, src_ip: str, dst_ip: str,
                            src_port: int, dst_port: int, payload: bytes = b"",
                            ttl: int = 64) -> bytes:
    """Build one synthetic Ethernet/IPv4/TCP frame (no checksum validation)."""
    eth = mac_bytes(dst_mac) + mac_bytes(src_mac) + struct.pack("!H", 0x0800)
    total_len = 20 + 20 + len(payload)
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, total_len, 0, 0, ttl, 6, 0,
                     ipv4_bytes(src_ip), ipv4_bytes(dst_ip))
    tcp = struct.pack("!HHIIHHHH", src_port, dst_port, 0, 0, 0x5000, 0, 0, 0)
    return eth + ip + tcp + payload


def build_ethernet_ipv4_udp(dst_mac: str, src_mac: str, src_ip: str, dst_ip: str,
                            src_port: int, dst_port: int, payload: bytes = b"",
                            ttl: int = 64) -> bytes:
    """Build one synthetic Ethernet/IPv4/UDP frame."""
    eth = mac_bytes(dst_mac) + mac_bytes(src_mac) + struct.pack("!H", 0x0800)
    total_len = 20 + 8 + len(payload)
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, total_len, 0, 0, ttl, 17, 0,
                     ipv4_bytes(src_ip), ipv4_bytes(dst_ip))
    udp = struct.pack("!HHHH", src_port, dst_port, 8 + len(payload), 0)
    return eth + ip + udp + payload
