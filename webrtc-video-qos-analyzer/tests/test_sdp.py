"""Tests for SDP parsing and offer/answer validation."""

from webrtc_qos.sdp import parse_sdp, validate_offer_answer, validate_session

OFFER = """v=0
o=- 1 1 IN IP4 127.0.0.1
s=-
t=0 0
a=group:BUNDLE 0
m=video 9 UDP/TLS/RTP/SAVPF 96 97
c=IN IP4 0.0.0.0
a=rtpmap:96 H264/90000
a=rtpmap:97 VP8/90000
a=fmtp:96 profile-level-id=42e01f;level-asymmetry-allowed=1
a=ice-ufrag:abc123
a=ice-pwd:def45678901234567890
a=fingerprint:sha-256 AA:BB:CC:DD
a=sendrecv
a=simulcast:send 1;2;3
a=rid:1 send
a=rid:2 send
a=rid:3 send
m=audio 9 UDP/TLS/RTP/SAVPF 111
c=IN IP4 0.0.0.0
a=rtpmap:111 opus/48000/2
a=ice-ufrag:abc123
a=ice-pwd:def45678901234567890
a=fingerprint:sha-256 AA:BB:CC:DD
a=sendrecv
"""

ANSWER = """v=0
o=- 2 1 IN IP4 127.0.0.1
s=-
t=0 0
a=group:BUNDLE 0
m=video 9 UDP/TLS/RTP/SAVPF 96 97
c=IN IP4 0.0.0.0
a=rtpmap:96 H264/90000
a=rtpmap:97 VP8/90000
a=ice-ufrag:xyz789
a=ice-pwd:fedcba09876543210987
a=fingerprint:sha-256 11:22:33:44
a=sendrecv
m=audio 9 UDP/TLS/RTP/SAVPF 111
c=IN IP4 0.0.0.0
a=rtpmap:111 opus/48000/2
a=ice-ufrag:xyz789
a=ice-pwd:fedcba09876543210987
a=fingerprint:sha-256 11:22:33:44
a=sendrecv
"""


def test_parse_offer_media_sections():
    sdp = parse_sdp(OFFER)
    assert len(sdp.media) == 2
    assert sdp.video_sections()[0].kind == "video"
    assert sdp.audio_sections()[0].kind == "audio"


def test_parse_offer_codecs():
    video = parse_sdp(OFFER).video_sections()[0]
    assert video.codecs[96] == "H264"
    assert video.codecs[97] == "VP8"
    assert video.fmtp[96].startswith("profile-level-id=42e01f")


def test_parse_ice_and_dtls():
    video = parse_sdp(OFFER).video_sections()[0]
    assert video.ice_ufrag == "abc123"
    assert video.ice_pwd == "def45678901234567890"
    assert video.fingerprint == "sha-256 AA:BB:CC:DD"


def test_parse_simulcast_and_rids():
    video = parse_sdp(OFFER).video_sections()[0]
    assert video.simulcast == "send 1;2;3"
    assert video.rids == ["1", "2", "3"]


def test_parse_direction_default_sendrecv():
    sdp = parse_sdp("m=video 9 UDP/TLS/RTP/SAVPF 96\na=rtpmap:96 VP9/90000\n")
    assert sdp.media[0].direction == "sendrecv"


def test_parse_direction_recvonly():
    sdp = parse_sdp("m=video 9 UDP/TLS/RTP/SAVPF 96\na=rtpmap:96 VP9/90000\na=recvonly\n")
    assert sdp.media[0].direction == "recvonly"


def test_validate_clean_offer():
    assert validate_session(parse_sdp(OFFER)) == []


def test_validate_missing_ice_ufrag():
    sdp = parse_sdp("m=video 9 UDP/TLS/RTP/SAVPF 96\na=rtpmap:96 H264/90000\na=ice-pwd:x\na=fingerprint:sha-256 AA\n")
    problems = validate_session(sdp)
    assert any("ice-ufrag" in p for p in problems)


def test_validate_missing_fingerprint():
    sdp = parse_sdp("m=video 9 UDP/TLS/RTP/SAVPF 96\na=rtpmap:96 H264/90000\na=ice-ufrag:x\na=ice-pwd:y\n")
    problems = validate_session(sdp)
    assert any("fingerprint" in p for p in problems)


def test_validate_unknown_video_codec():
    sdp = parse_sdp("m=video 9 UDP/TLS/RTP/SAVPF 120\na=rtpmap:120 XVID/90000\na=ice-ufrag:x\na=ice-pwd:y\na=fingerprint:sha-256 AA\n")
    problems = validate_session(sdp)
    assert any("no known video codec" in p for p in problems)


def test_validate_empty_sdp():
    assert validate_session(parse_sdp("")) == ["no media sections"]


def test_validate_matching_offer_answer():
    assert validate_offer_answer(parse_sdp(OFFER), parse_sdp(ANSWER)) == []


def test_validate_answer_drops_codec():
    answer = ANSWER.replace("a=rtpmap:96 H264/90000\n", "a=rtpmap:96 VP9/90000\n", 1)
    problems = validate_offer_answer(parse_sdp(OFFER), parse_sdp(answer))
    assert any("drops offered codec" in p for p in problems)


def test_validate_answer_rejects_section():
    answer = ANSWER.replace("a=sendrecv\n", "a=inactive\n", 1)
    problems = validate_offer_answer(parse_sdp(OFFER), parse_sdp(answer))
    assert any("rejects an active offer" in p for p in problems)


def test_validate_direction_mismatch():
    offer = OFFER.replace("a=sendrecv\n", "a=sendonly\n", 1)
    answer = ANSWER.replace("a=sendrecv\n", "a=sendonly\n", 1)
    problems = validate_offer_answer(parse_sdp(offer), parse_sdp(answer))
    assert any("sendonly answered with sendonly" in p for p in problems)


def test_validate_media_count_mismatch():
    answer = ANSWER.split("m=audio")[0]
    problems = validate_offer_answer(parse_sdp(OFFER), parse_sdp(answer))
    assert any("media sections" in p for p in problems)
