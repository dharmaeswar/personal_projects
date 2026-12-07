"""Header parser: raw bytes -> Packet, with bounds-checked quarantine.

Mirrors what a P4 parser does (extract Ethernet, then IPv4, then
TCP/UDP by protocol number) and what a data-plane program must do with
a frame it cannot parse: quarantine it with a reason instead of
passing it on.
"""
from __future__ import annotations

import struct

from .packet import Packet

ETHERTYPE_IPV4 = 0x0800
IP_PROTO_TCP = 6
IP_PROTO_UDP = 17
MIN_ETHERNET = 14
MIN_IPV4 = 20
MIN_TCP = 20
MIN_UDP = 8


class ParseError(ValueError):
    """Raised when a frame cannot be parsed; the caller quarantines it."""


def parse(raw: bytes, ingress_port: int = 0) -> Packet:
    """Parse one frame. Raises ParseError on any malformed input."""
    if len(raw) < MIN_ETHERNET:
        raise ParseError(f"frame too short: {len(raw)} bytes < 14")
    pkt = Packet(raw=raw, ingress_port=ingress_port)
    pkt.dst_mac = raw[0:6]
    pkt.src_mac = raw[6:12]
    pkt.ethertype = struct.unpack("!H", raw[12:14])[0]
    if pkt.ethertype != ETHERTYPE_IPV4:
        raise ParseError(f"unsupported ethertype 0x{pkt.ethertype:04x}")
    if len(raw) < MIN_ETHERNET + MIN_IPV4:
        raise ParseError("frame too short for IPv4 header")
    ip = raw[MIN_ETHERNET:]
    version_ihl = ip[0]
    if version_ihl >> 4 != 4:
        raise ParseError(f"not IPv4: version {version_ihl >> 4}")
    ihl = (version_ihl & 0x0F) * 4
    if ihl < MIN_IPV4:
        raise ParseError(f"IPv4 header too short: IHL {ihl}")
    if len(ip) < ihl:
        raise ParseError("truncated IPv4 header")
    total_len = struct.unpack("!H", ip[2:4])[0]
    if total_len > len(ip):
        raise ParseError(f"IPv4 total length {total_len} exceeds frame {len(ip)}")
    pkt.ttl = ip[8]
    pkt.ip_proto = ip[9]
    pkt.src_ip = ip[12:16]
    pkt.dst_ip = ip[16:20]
    transport = ip[ihl:total_len]
    if pkt.ip_proto == IP_PROTO_TCP:
        if len(transport) < MIN_TCP:
            raise ParseError("truncated TCP header")
        pkt.src_port, pkt.dst_port = struct.unpack("!HH", transport[0:4])
        data_offset = (transport[12] >> 4) * 4
        pkt.payload = transport[data_offset:]
    elif pkt.ip_proto == IP_PROTO_UDP:
        if len(transport) < MIN_UDP:
            raise ParseError("truncated UDP header")
        pkt.src_port, pkt.dst_port = struct.unpack("!HH", transport[0:4])
        pkt.payload = transport[MIN_UDP:]
    else:
        raise ParseError(f"unsupported IP protocol {pkt.ip_proto}")
    return pkt
