"""SIP dialog / transaction state tracking for one Call-ID (RFC 3261 §12)."""
from __future__ import annotations
import enum
from .message import SipMessage


class DialogState(enum.Enum):
    IDLE = "idle"
    TRYING = "trying"        # INVITE sent, no provisional yet
    PROCEEDING = "proceeding"  # 1xx received
    CONFIRMED = "confirmed"  # 2xx + ACK
    TERMINATED = "terminated"


class Dialog:
    """Feed messages for one Call-ID; illegal transitions are recorded, not raised."""

    def __init__(self, call_id: str):
        self.call_id = call_id
        self.state = DialogState.IDLE
        self.from_tag = ""
        self.to_tag = ""
        self.invite_cseq = 0
        self.errors: list[str] = []
        self.messages: list[SipMessage] = []

    def feed(self, msg: SipMessage) -> DialogState:
        if msg.call_id != self.call_id:
            self.errors.append(f"Call-ID mismatch: {msg.call_id!r} != {self.call_id!r}")
            return self.state
        self.messages.append(msg)
        if msg.from_tag:
            self.from_tag = self.from_tag or msg.from_tag
        if msg.to_tag:
            self.to_tag = self.to_tag or msg.to_tag
        if msg.is_request:
            self._request(msg)
        else:
            self._response(msg)
        return self.state

    def _request(self, msg: SipMessage) -> None:
        if msg.method == "INVITE":
            if self.state is DialogState.IDLE:
                self.state = DialogState.TRYING
                self.invite_cseq = msg.cseq[0]
            elif self.state is DialogState.CONFIRMED:
                pass  # re-INVITE inside a confirmed dialog
            else:
                self.errors.append(f"INVITE in state {self.state.value}")
        elif msg.method == "ACK":
            if self.state is DialogState.CONFIRMED:
                pass
            elif self.state in (DialogState.TRYING, DialogState.PROCEEDING):
                self.errors.append("ACK before final response")
            else:
                self.errors.append(f"ACK in state {self.state.value}")
        elif msg.method == "BYE":
            if self.state is DialogState.CONFIRMED:
                self.state = DialogState.TERMINATED
            else:
                self.errors.append(f"BYE in state {self.state.value}")
        elif msg.method == "CANCEL":
            if self.state in (DialogState.TRYING, DialogState.PROCEEDING):
                self.state = DialogState.TERMINATED
            else:
                self.errors.append(f"CANCEL in state {self.state.value}")

    def _response(self, msg: SipMessage) -> None:
        code = msg.status_code
        if 100 <= code < 200:
            if self.state is DialogState.TRYING:
                self.state = DialogState.PROCEEDING
        elif 200 <= code < 300:
            if msg.cseq[1] == "INVITE" and self.state in (
                    DialogState.TRYING, DialogState.PROCEEDING):
                self.state = DialogState.CONFIRMED
        elif code >= 300:
            if msg.cseq[1] == "INVITE" and self.state in (
                    DialogState.TRYING, DialogState.PROCEEDING):
                self.state = DialogState.TERMINATED
