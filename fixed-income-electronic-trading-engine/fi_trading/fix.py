"""FIX 4.4 message building, parsing and session handling.

A small subset of the FIX protocol covering the messages a trading
engine exchanges with an execution venue: NewOrderSingle (35=D),
ExecutionReport (35=8) and OrderCancelRequest (35=F). The field
separator is SOH (0x01); BodyLength (tag 9) and CheckSum (tag 10) are
computed per the spec, and sequence numbers are tracked so a gap is
never silently accepted.

All data is synthetic. This models the protocol; it is not a live
venue connection.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone

SOH = "\x01"
BEGIN_STRING = "FIX.4.4"


def sending_time_now() -> str:
    """UTC sending time in FIX format, millisecond precision."""
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S.%f")[:-3]


def compute_checksum(text: str) -> str:
    """Checksum: sum of all bytes modulo 256, zero-padded to 3 digits."""
    return f"{sum(text.encode('ascii')) % 256:03d}"


def build_message(
    msg_type: str,
    body_fields: list[tuple[int, str]],
    seq_num: int,
    sender: str = "TRD-ENG",
    target: str = "VENUE",
    sending_time: str | None = None,
) -> str:
    """Build a complete FIX message with header, BodyLength and CheckSum.

    BodyLength (tag 9) is the byte length of everything after the
    BodyLength field up to and including the SOH before tag 10.
    """
    header = [
        (35, msg_type),
        (49, sender),
        (56, target),
        (34, str(seq_num)),
        (52, sending_time or sending_time_now()),
    ]
    body = "".join(f"{tag}={value}{SOH}" for tag, value in header + body_fields)
    message = f"8={BEGIN_STRING}{SOH}9={len(body.encode('ascii'))}{SOH}" + body
    return message + f"10={compute_checksum(message)}{SOH}"


def parse_message(raw: str) -> dict[int, str]:
    """Parse a FIX message into tag -> value, validating the envelope.

    Raises ValueError on a bad checksum, a wrong BodyLength, a missing
    BeginString, or a malformed field. The checksum is checked before
    any field is trusted.
    """
    if not raw.endswith(SOH):
        raise ValueError("message must end with SOH")
    fields = raw[:-1].split(SOH)
    parsed: dict[int, str] = {}
    for item in fields:
        if "=" not in item:
            raise ValueError(f"malformed field: {item!r}")
        tag, _, value = item.partition("=")
        try:
            parsed[int(tag)] = value
        except ValueError:
            raise ValueError(f"non-numeric tag: {tag!r}") from None
    if parsed.get(8) != BEGIN_STRING:
        raise ValueError(f"unsupported BeginString: {parsed.get(8)!r}")
    if 9 not in parsed or 10 not in parsed:
        raise ValueError("message missing BodyLength (9) or CheckSum (10)")
    body_start = raw.index(f"9={parsed[9]}{SOH}") + len(f"9={parsed[9]}{SOH}")
    check_start = raw.rindex(f"10={parsed[10]}{SOH}")
    body = raw[body_start:check_start]
    if len(body.encode("ascii")) != int(parsed[9]):
        raise ValueError(
            f"BodyLength mismatch: tag 9 says {parsed[9]}, body is "
            f"{len(body.encode('ascii'))} bytes"
        )
    if compute_checksum(raw[:check_start]) != parsed[10]:
        raise ValueError("CheckSum mismatch: message was altered or corrupted")
    return parsed


def new_order_single(
    seq_num: int,
    cl_ord_id: str,
    symbol: str,
    side: str,
    quantity: int,
    price: float | None = None,
    sender: str = "TRD-ENG",
    target: str = "VENUE",
    sending_time: str | None = None,
) -> str:
    """NewOrderSingle (35=D). side: '1' buy, '2' sell. price None means
    a market order (OrdType 1); otherwise a limit order (OrdType 2)."""
    fields: list[tuple[int, str]] = [
        (11, cl_ord_id),
        (55, symbol),
        (54, side),
        (38, str(quantity)),
        (40, "1" if price is None else "2"),
        (59, "0"),  # Day time-in-force
    ]
    if price is not None:
        fields.append((44, f"{price:.4f}"))
    return build_message("D", fields, seq_num, sender, target, sending_time)


def execution_report(
    seq_num: int,
    order_id: str,
    exec_id: str,
    exec_type: str,
    ord_status: str,
    cl_ord_id: str,
    symbol: str,
    side: str,
    order_qty: int,
    last_qty: int,
    last_px: float,
    cum_qty: int,
    leaves_qty: int,
    sender: str = "VENUE",
    target: str = "TRD-ENG",
    sending_time: str | None = None,
) -> str:
    """ExecutionReport (35=8). exec_type / ord_status use FIX values:
    '0' new, '1' partial fill, '2' fill, '4' cancelled, '8' rejected."""
    fields: list[tuple[int, str]] = [
        (37, order_id),
        (17, exec_id),
        (150, exec_type),
        (39, ord_status),
        (11, cl_ord_id),
        (55, symbol),
        (54, side),
        (38, str(order_qty)),
        (32, str(last_qty)),
        (31, f"{last_px:.4f}"),
        (14, str(cum_qty)),
        (151, str(leaves_qty)),
    ]
    return build_message("8", fields, seq_num, sender, target, sending_time)


def cancel_request(
    seq_num: int,
    orig_cl_ord_id: str,
    cl_ord_id: str,
    symbol: str,
    side: str,
    quantity: int,
    sender: str = "TRD-ENG",
    target: str = "VENUE",
    sending_time: str | None = None,
) -> str:
    """OrderCancelRequest (35=F)."""
    fields: list[tuple[int, str]] = [
        (41, orig_cl_ord_id),
        (11, cl_ord_id),
        (55, symbol),
        (54, side),
        (38, str(quantity)),
    ]
    return build_message("F", fields, seq_num, sender, target, sending_time)


@dataclass
class FIXSession:
    """One FIX session: outgoing sequence numbers, incoming sequence
    validation, and a log of everything sent and received. A gap in
    the incoming sequence raises instead of being silently skipped,
    because a missed ExecutionReport can mean a missed fill."""

    sender: str = "TRD-ENG"
    target: str = "VENUE"
    next_out_seq: int = 1
    next_in_seq: int = 1
    sent: list[str] = field(default_factory=list)
    received: list[dict[int, str]] = field(default_factory=list)

    def send(self, msg_type: str, body_fields: list[tuple[int, str]]) -> str:
        message = build_message(
            msg_type, body_fields, self.next_out_seq, self.sender, self.target
        )
        self.next_out_seq += 1
        self.sent.append(message)
        return message

    def send_new_order(
        self,
        cl_ord_id: str,
        symbol: str,
        side: str,
        quantity: int,
        price: float | None = None,
    ) -> str:
        message = new_order_single(
            self.next_out_seq, cl_ord_id, symbol, side, quantity, price,
            self.sender, self.target,
        )
        self.next_out_seq += 1
        self.sent.append(message)
        return message

    def receive(self, raw: str) -> dict[int, str]:
        """Validate and accept an incoming message. Raises ValueError
        on a checksum failure or a sequence gap."""
        parsed = parse_message(raw)
        seq = int(parsed.get(34, "0"))
        if seq != self.next_in_seq:
            raise ValueError(
                f"sequence gap: expected {self.next_in_seq}, got {seq}"
            )
        self.next_in_seq += 1
        self.received.append(parsed)
        return parsed
