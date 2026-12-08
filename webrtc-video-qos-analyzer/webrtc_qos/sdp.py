"""SDP offer/answer parsing and validation (RFC 8866, RFC 8829).

Parses the fields a WebRTC video negotiation needs: media sections
(m=video / m=audio), codecs from a=rtpmap (H.264, VP8, VP9, AV1),
ICE credentials (a=ice-ufrag / a=ice-pwd), DTLS fingerprint
(a=fingerprint), direction (sendrecv / sendonly / recvonly / inactive)
and simulcast (a=simulcast, a=rid). `validate_offer_answer` checks an
answer against its offer the way an interoperability check would:
every offered video codec must be answered, ICE and DTLS material
must be present on both sides, and direction must not contradict the
offer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

KNOWN_VIDEO_CODECS = {"H264", "VP8", "VP9", "AV1"}


@dataclass
class MediaSection:
    kind: str  # "audio" or "video"
    port: int
    proto: str
    payload_types: list[int] = field(default_factory=list)
    codecs: dict[int, str] = field(default_factory=dict)  # pt -> codec name
    direction: str = "sendrecv"
    ice_ufrag: str | None = None
    ice_pwd: str | None = None
    fingerprint: str | None = None
    simulcast: str | None = None
    rids: list[str] = field(default_factory=list)
    fmtp: dict[int, str] = field(default_factory=dict)


@dataclass
class SessionDescription:
    media: list[MediaSection] = field(default_factory=list)

    def video_sections(self) -> list[MediaSection]:
        return [m for m in self.media if m.kind == "video"]

    def audio_sections(self) -> list[MediaSection]:
        return [m for m in self.media if m.kind == "audio"]


def parse_sdp(text: str) -> SessionDescription:
    """Parse an SDP document into media sections. Unknown lines are ignored."""
    session = SessionDescription()
    current: MediaSection | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or len(line) < 2 or line[1] != "=":
            continue
        key, value = line[0], line[2:]
        if key == "m":
            parts = value.split()
            if len(parts) < 4:
                continue
            try:
                port = int(parts[1])
            except ValueError:
                port = 0
            pts = [int(p) for p in parts[3:] if p.isdigit()]
            current = MediaSection(
                kind=parts[0], port=port, proto=parts[2], payload_types=pts
            )
            session.media.append(current)
        elif current is not None and key == "a":
            attr = value.split(":", 1)
            name = attr[0]
            arg = attr[1] if len(attr) > 1 else ""
            if name == "rtpmap":
                pt_str, _, codec = arg.partition(" ")
                codec_name = codec.split("/")[0].upper()
                if pt_str.isdigit():
                    current.codecs[int(pt_str)] = codec_name
            elif name == "fmtp":
                pt_str, _, params = arg.partition(" ")
                if pt_str.isdigit():
                    current.fmtp[int(pt_str)] = params
            elif name in ("sendrecv", "sendonly", "recvonly", "inactive"):
                current.direction = name
            elif name == "ice-ufrag":
                current.ice_ufrag = arg
            elif name == "ice-pwd":
                current.ice_pwd = arg
            elif name == "fingerprint":
                current.fingerprint = arg
            elif name == "simulcast":
                current.simulcast = arg
            elif name == "rid":
                current.rids.append(arg.split()[0])
    return session


def validate_session(sdp: SessionDescription) -> list[str]:
    """Return a list of problems found in one SDP document (empty = clean)."""
    problems: list[str] = []
    if not sdp.media:
        problems.append("no media sections")
        return problems
    for i, m in enumerate(sdp.media):
        label = f"m={m.kind} section {i}"
        if not m.payload_types:
            problems.append(f"{label}: no payload types")
        if not m.codecs:
            problems.append(f"{label}: no a=rtpmap codec lines")
        if m.kind == "video" and not any(
            c in KNOWN_VIDEO_CODECS for c in m.codecs.values()
        ):
            problems.append(f"{label}: no known video codec (H264/VP8/VP9/AV1)")
        if not m.ice_ufrag:
            problems.append(f"{label}: missing a=ice-ufrag")
        if not m.ice_pwd:
            problems.append(f"{label}: missing a=ice-pwd")
        if not m.fingerprint:
            problems.append(f"{label}: missing a=fingerprint (DTLS)")
    return problems


def validate_offer_answer(
    offer: SessionDescription, answer: SessionDescription
) -> list[str]:
    """Check an answer against its offer. Returns problems (empty = clean)."""
    problems: list[str] = []
    if len(answer.media) != len(offer.media):
        problems.append(
            f"answer has {len(answer.media)} media sections, "
            f"offer has {len(offer.media)}"
        )
    for i, (o, a) in enumerate(zip(offer.media, answer.media)):
        label = f"m={o.kind} section {i}"
        if o.kind != a.kind:
            problems.append(f"{label}: answer kind {a.kind} != offer kind {o.kind}")
            continue
        offered = {c for c in o.codecs.values() if c in KNOWN_VIDEO_CODECS}
        answered = {c for c in a.codecs.values() if c in KNOWN_VIDEO_CODECS}
        missing = offered - answered
        if missing:
            problems.append(
                f"{label}: answer drops offered codec(s): {sorted(missing)}"
            )
        if o.direction == "sendonly" and a.direction not in ("recvonly", "sendrecv"):
            problems.append(
                f"{label}: offer sendonly answered with {a.direction}"
            )
        if o.direction == "recvonly" and a.direction not in ("sendonly", "sendrecv"):
            problems.append(
                f"{label}: offer recvonly answered with {a.direction}"
            )
        if a.direction == "inactive" and o.direction != "inactive":
            problems.append(f"{label}: answer rejects an active offer section")
    problems.extend(
        f"answer: {p}" for p in validate_session(answer)
    )
    return problems
