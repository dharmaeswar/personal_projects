"""Minimal RFC 3261 SIP message parser (requests and responses)."""
from __future__ import annotations
from dataclasses import dataclass, field

METHODS = {"INVITE", "ACK", "BYE", "CANCEL", "OPTIONS", "REGISTER",
           "SUBSCRIBE", "NOTIFY", "REFER", "UPDATE", "PRACK", "INFO"}


@dataclass
class SipMessage:
    is_request: bool
    method: str = ""            # requests
    request_uri: str = ""
    status_code: int = 0        # responses
    reason: str = ""
    headers: dict = field(default_factory=dict)  # lower-case name -> [values]
    body: str = ""

    def header(self, name: str, default: str = "") -> str:
        vals = self.headers.get(name.lower())
        return vals[0] if vals else default

    @property
    def call_id(self) -> str:
        return self.header("call-id")

    @property
    def cseq(self) -> tuple:
        raw = self.header("cseq").split()
        if len(raw) == 2 and raw[0].isdigit():
            return int(raw[0]), raw[1].upper()
        return 0, ""

    @property
    def from_tag(self) -> str:
        return _tag(self.header("from"))

    @property
    def to_tag(self) -> str:
        return _tag(self.header("to"))

    @property
    def via_transport(self) -> str:
        via = self.header("via")
        # SIP/2.0/TLS host;branch=...
        parts = via.split("/", 2)
        if len(parts) == 3:
            return parts[2].split()[0].upper()
        return ""

    @property
    def branch(self) -> str:
        for part in self.header("via").split(";"):
            if part.strip().startswith("branch="):
                return part.strip()[7:]
        return ""


def _tag(header_value: str) -> str:
    for part in header_value.split(";"):
        if part.strip().startswith("tag="):
            return part.strip()[4:]
    return ""


def parse_message(text: str) -> SipMessage:
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    lines = [l for l in head.split("\n") if l.strip()]
    if not lines:
        raise ValueError("empty SIP message")
    start = lines[0].strip()
    msg = SipMessage(is_request=False, body=body.strip())
    if start.startswith("SIP/2.0"):
        parts = start.split(None, 2)
        if len(parts) < 2 or not parts[1].isdigit():
            raise ValueError(f"bad status line: {start!r}")
        msg.status_code = int(parts[1])
        msg.reason = parts[2] if len(parts) > 2 else ""
    else:
        parts = start.split()
        if len(parts) != 3 or parts[0].upper() not in METHODS or parts[2] != "SIP/2.0":
            raise ValueError(f"bad request line: {start!r}")
        msg.is_request = True
        msg.method = parts[0].upper()
        msg.request_uri = parts[1]
    for line in lines[1:]:
        if ":" not in line:
            raise ValueError(f"bad header line: {line!r}")
        name, value = line.split(":", 1)
        msg.headers.setdefault(name.strip().lower(), []).append(value.strip())
    if not msg.call_id:
        raise ValueError("missing Call-ID header")
    return msg
