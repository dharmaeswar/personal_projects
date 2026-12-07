"""Match-action tables: L2 MAC forwarding, L3 longest-prefix match, ACL.

Each table is a small exact model of the table a P4 program declares:
keys, actions, a capacity limit, and a named entry for every decision
so a forwarded or dropped packet is explainable in one line.
"""
from __future__ import annotations

from .packet import ipv4_bytes, ipv4_text, mac_text


class TableFullError(ValueError):
    """Raised when an insert would exceed a table's hardware budget."""


class MacTable:
    """L2 forwarding table: destination MAC -> egress port."""

    def __init__(self, capacity: int = 1024):
        self.capacity = capacity
        self.entries: dict[bytes, int] = {}

    def learn(self, mac: bytes, port: int) -> str:
        if mac in self.entries:
            self.entries[mac] = port
            return f"mac-update {mac_text(mac)} -> port {port}"
        if len(self.entries) >= self.capacity:
            raise TableFullError(f"MAC table full at {self.capacity} entries")
        self.entries[mac] = port
        return f"mac-learn {mac_text(mac)} -> port {port}"

    def lookup(self, mac: bytes) -> int | None:
        return self.entries.get(mac)


class LpmTable:
    """L3 routing table: longest-prefix-match on destination IPv4."""

    def __init__(self, capacity: int = 512):
        self.capacity = capacity
        # (prefix_bytes, prefix_len) -> (next_hop, egress_port)
        self.entries: dict[tuple[bytes, int], tuple[str, int]] = {}

    @staticmethod
    def _masked(addr: bytes, prefix_len: int) -> bytes:
        n_bytes, rem = divmod(prefix_len, 8)
        out = bytearray(addr[:n_bytes])
        if rem:
            mask = (0xFF << (8 - rem)) & 0xFF
            out.append(addr[n_bytes] & mask)
        return bytes(out).ljust(4, b"\x00")

    def insert(self, prefix: str, prefix_len: int, next_hop: str, port: int) -> str:
        key = (self._masked(ipv4_bytes(prefix), prefix_len), prefix_len)
        if key not in self.entries and len(self.entries) >= self.capacity:
            raise TableFullError(f"LPM table full at {self.capacity} entries")
        self.entries[key] = (next_hop, port)
        return f"lpm-insert {prefix}/{prefix_len} -> {next_hop} port {port}"

    def lookup(self, dst_ip: bytes) -> tuple[str, int, str] | None:
        """Return (next_hop, port, matched_prefix) for the longest match."""
        best = None
        for (prefix, plen), (nh, port) in self.entries.items():
            if self._masked(dst_ip, plen) == prefix:
                if best is None or plen > best[2]:
                    best = (nh, port, plen, prefix)
        if best is None:
            return None
        nh, port, plen, prefix = best
        return nh, port, f"{ipv4_text(prefix)}/{plen}"


class AclTable:
    """Ordered first-match ACL: (src prefix, dst port, proto) -> allow/deny."""

    def __init__(self, capacity: int = 256):
        self.capacity = capacity
        # (src_prefix, src_len, dst_port, proto, action, name)
        self.rules: list[tuple[bytes, int, int, int, str, str]] = []

    def add_rule(self, src_prefix: str, src_len: int, dst_port: int,
                 proto: int, action: str, name: str) -> str:
        if len(self.rules) >= self.capacity:
            raise TableFullError(f"ACL full at {self.capacity} rules")
        if action not in ("allow", "deny"):
            raise ValueError(f"bad ACL action: {action!r}")
        self.rules.append((ipv4_bytes(src_prefix), src_len, dst_port, proto,
                           action, name))
        return f"acl-add {name}: {action}"

    def check(self, src_ip: bytes, dst_port: int, proto: int) -> tuple[str, str]:
        """First matching rule wins; default is deny."""
        for prefix, plen, port, pr, action, name in self.rules:
            if port != 0 and port != dst_port:
                continue
            if pr != 0 and pr != proto:
                continue
            if LpmTable._masked(src_ip, plen) != LpmTable._masked(prefix, plen):
                continue
            return action, name
        return "deny", "default-deny"
