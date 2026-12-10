"""SBC-style policy checks: allowed methods, transport security, header rules,
routing to a next-hop trunk, and media (SDP) security requirements."""
from __future__ import annotations
from dataclasses import dataclass, field
from .message import SipMessage


@dataclass
class SbcPolicy:
    allowed_methods: set = field(default_factory=lambda: {
        "INVITE", "ACK", "BYE", "CANCEL", "OPTIONS", "UPDATE", "PRACK", "REFER"})
    require_tls: bool = True          # Via transport must be TLS
    require_srtp: bool = True         # SDP m-line must offer RTP/SAVP
    strip_headers: tuple = ("x-internal-route", "x-debug")  # topology hiding
    allowed_domains: tuple = ("voice.example.net",)
    max_forwards_min: int = 1


@dataclass
class PolicyResult:
    accepted: bool
    violations: list = field(default_factory=list)
    stripped: list = field(default_factory=list)
    next_hop: str = ""


def _domain(uri: str) -> str:
    host = uri.split("@", 1)[-1]
    return host.split(":")[0].split(";")[0].strip().lower()


def check_message(msg: SipMessage, policy: SbcPolicy) -> PolicyResult:
    violations, stripped = [], []
    if msg.is_request and msg.method not in policy.allowed_methods:
        violations.append(f"method {msg.method} not allowed by SBC policy")
    if policy.require_tls and msg.via_transport != "TLS":
        violations.append(f"Via transport {msg.via_transport or 'missing'} is not TLS")
    if msg.is_request:
        domain = _domain(msg.request_uri)
        if policy.allowed_domains and domain not in policy.allowed_domains:
            violations.append(f"Request-URI domain {domain} not in allowed trunks")
        mf = msg.header("max-forwards")
        if mf.isdigit() and int(mf) < policy.max_forwards_min:
            violations.append("Max-Forwards exhausted (possible loop)")
    for name in policy.strip_headers:
        if name in msg.headers:
            stripped.append(name)
    if policy.require_srtp and msg.body:
        for line in msg.body.splitlines():
            if line.startswith("m=audio") and "RTP/SAVP" not in line and "RTP/SAVPF" not in line:
                violations.append("SDP audio m-line does not offer SRTP (RTP/SAVP)")
    next_hop = ""
    if msg.is_request and not violations:
        next_hop = f"sips:{_domain(msg.request_uri)}:5061"
    return PolicyResult(accepted=not violations, violations=violations,
                        stripped=stripped, next_hop=next_hop)
