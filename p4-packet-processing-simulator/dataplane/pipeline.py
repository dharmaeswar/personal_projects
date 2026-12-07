"""Pipeline: parse -> L2 -> L3 -> ACL -> egress, with a decision trace.

Mirrors the stage order of a P4 data-plane program and the SDK
behaviour the role describes: every packet leaves a trace naming the
table entry or rule that decided its fate, so a dropped or misrouted
packet can be debugged from the trace alone.
"""
from __future__ import annotations

from .packet import Packet, ipv4_text, mac_text
from .parser import ParseError, parse
from .tables import AclTable, LpmTable, MacTable


class Counters:
    def __init__(self):
        self.received = 0
        self.forwarded = 0
        self.flooded = 0
        self.dropped_parse = 0
        self.dropped_ttl = 0
        self.dropped_no_route = 0
        self.dropped_acl = 0

    def summary(self) -> dict:
        return {
            "received": self.received,
            "forwarded": self.forwarded,
            "flooded": self.flooded,
            "dropped_parse": self.dropped_parse,
            "dropped_ttl": self.dropped_ttl,
            "dropped_no_route": self.dropped_no_route,
            "dropped_acl": self.dropped_acl,
        }


class Pipeline:
    """A programmable packet pipeline over the three match-action tables."""

    def __init__(self, mac_table: MacTable | None = None,
                 lpm_table: LpmTable | None = None,
                 acl_table: AclTable | None = None,
                 flood_ports: tuple[int, ...] = (1, 2, 3, 4)):
        self.mac = mac_table or MacTable()
        self.lpm = lpm_table or LpmTable()
        self.acl = acl_table or AclTable()
        self.flood_ports = flood_ports
        self.counters = Counters()
        self.quarantine: list[tuple[bytes, str]] = []

    def process(self, raw: bytes, ingress_port: int = 0) -> Packet:
        """Run one frame through the pipeline; always returns a Packet."""
        self.counters.received += 1
        try:
            pkt = parse(raw, ingress_port)
        except ParseError as exc:
            self.counters.dropped_parse += 1
            self.quarantine.append((raw, str(exc)))
            bad = Packet(raw=raw, ingress_port=ingress_port)
            bad.drop(f"parse-error: {exc}")
            return bad
        pkt.note("parse", f"eth {mac_text(pkt.src_mac)} -> {mac_text(pkt.dst_mac)}, "
                          f"ip {ipv4_text(pkt.src_ip)} -> {ipv4_text(pkt.dst_ip)} "
                          f"proto {pkt.ip_proto} ttl {pkt.ttl}")
        # L2: learn the source MAC, then look up the destination MAC.
        try:
            pkt.note("l2-learn", self.mac.learn(pkt.src_mac, ingress_port))
        except Exception as exc:  # table full: keep forwarding, log it
            pkt.note("l2-learn", f"skipped: {exc}")
        port = self.mac.lookup(pkt.dst_mac)
        if port is not None:
            pkt.note("l2", f"mac-hit {mac_text(pkt.dst_mac)} -> port {port}")
            pkt.egress_port = port
        else:
            pkt.note("l2", f"mac-miss {mac_text(pkt.dst_mac)}: flood")
        # TTL: a packet that arrives with TTL 1 (or 0) cannot be forwarded.
        if pkt.ttl <= 1:
            self.counters.dropped_ttl += 1
            pkt.drop(f"ttl-expired: ttl {pkt.ttl}")
            return pkt
        # L3: longest-prefix-match route for the destination IP.
        route = self.lpm.lookup(pkt.dst_ip)
        if route is None:
            self.counters.dropped_no_route += 1
            pkt.drop(f"no-route: {ipv4_text(pkt.dst_ip)}")
            return pkt
        next_hop, l3_port, prefix = route
        pkt.note("l3", f"lpm-hit {prefix} -> next-hop {next_hop} port {l3_port}")
        # ACL: first matching rule wins; default deny.
        action, rule = self.acl.check(pkt.src_ip, pkt.dst_port, pkt.ip_proto)
        pkt.note("acl", f"rule {rule}: {action}")
        if action != "allow":
            self.counters.dropped_acl += 1
            pkt.drop(f"acl-deny: rule {rule}")
            return pkt
        # Egress: L2 hit wins for the port; otherwise the L3 route's port.
        if pkt.egress_port < 0:
            pkt.egress_port = l3_port
            self.counters.flooded += 1
            pkt.note("egress", f"flood via l3 port {l3_port}")
        else:
            self.counters.forwarded += 1
            pkt.note("egress", f"forward port {pkt.egress_port}")
        return pkt
