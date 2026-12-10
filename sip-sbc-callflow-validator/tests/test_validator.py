import pytest
from sip_sbc import Dialog, DialogState, SbcPolicy, check_message, parse_message
from sip_sbc.telemetry import CallRecord, mos_estimate, summarize
from run_validator import invite, request, response, simulate


def test_parse_invite():
    m = parse_message(invite("c1@x"))
    assert m.is_request and m.method == "INVITE"
    assert m.call_id == "c1@x" and m.cseq == (1, "INVITE")
    assert m.from_tag == "ft-c1@x" and m.via_transport == "TLS"
    assert m.branch == "z9hG4bK-c1@x"


def test_parse_response():
    m = parse_message(response(180, "Ringing", "c1@x"))
    assert not m.is_request and m.status_code == 180 and m.to_tag == "tt-c1@x"


@pytest.mark.parametrize("bad", ["", "HELLO sip:x SIP/2.0\r\nCall-ID: a\r\n\r\n",
                                 "INVITE sip:x SIP/2.0\r\n\r\n"])
def test_parse_rejects_bad(bad):
    with pytest.raises(ValueError):
        parse_message(bad)


def test_dialog_happy_path():
    d = Dialog("c1@x")
    assert d.feed(parse_message(invite("c1@x"))) is DialogState.TRYING
    assert d.feed(parse_message(response(100, "Trying", "c1@x"))) is DialogState.PROCEEDING
    assert d.feed(parse_message(response(200, "OK", "c1@x"))) is DialogState.CONFIRMED
    d.feed(parse_message(request("ACK", "c1@x", 1)))
    assert d.feed(parse_message(request("BYE", "c1@x", 2))) is DialogState.TERMINATED
    assert d.errors == []


def test_dialog_busy_terminates():
    d = Dialog("c1@x")
    d.feed(parse_message(invite("c1@x")))
    assert d.feed(parse_message(response(486, "Busy Here", "c1@x"))) is DialogState.TERMINATED


def test_dialog_flags_early_ack_and_wrong_call_id():
    d = Dialog("c1@x")
    d.feed(parse_message(invite("c1@x")))
    d.feed(parse_message(request("ACK", "c1@x", 1)))
    d.feed(parse_message(invite("other@x")))
    assert len(d.errors) == 2


def test_policy_accepts_tls_srtp_invite():
    r = check_message(parse_message(invite("c1@x")), SbcPolicy())
    assert r.accepted and r.next_hop == "sips:voice.example.net:5061"


def test_policy_rejects_udp_and_plain_rtp():
    text = invite("c1@x").replace("SIP/2.0/TLS", "SIP/2.0/UDP").replace("RTP/SAVP", "RTP/AVP")
    r = check_message(parse_message(text), SbcPolicy())
    assert not r.accepted and len(r.violations) == 2


def test_policy_rejects_unknown_domain_and_method():
    text = invite("c1@x").replace("voice.example.net", "evil.example.org", 1)
    assert not check_message(parse_message(text), SbcPolicy()).accepted
    reg = invite("c1@x").replace("INVITE", "REGISTER").replace("1 INVITE", "1 REGISTER")
    assert not check_message(parse_message(reg), SbcPolicy()).accepted


def test_policy_strips_internal_headers():
    text = invite("c1@x").replace("Max-Forwards: 70",
                                  "Max-Forwards: 70\r\nX-Internal-Route: core-7")
    r = check_message(parse_message(text), SbcPolicy())
    assert r.accepted and r.stripped == ["x-internal-route"]


def test_telemetry_summary():
    recs = [CallRecord("a", 200, 1.0, 120.0, 0.0, 5.0),
            CallRecord("b", 486, 2.0), CallRecord("c", 503, 3.0),
            CallRecord("d", 200, 1.0, 60.0, 1.0, 30.0)]
    s = summarize(recs)
    assert s["calls"] == 4 and s["answered"] == 2 and s["asr_pct"] == 50.0
    assert s["failures"] == {486: 1, 503: 1} and s["avg_duration_s"] == 90.0


def test_mos_bounds():
    assert mos_estimate(0, 0) > 4.3
    assert mos_estimate(20, 200) == 1.0


def test_simulate_seeded():
    s = simulate(200, 42)
    assert s["calls"] == 200 and s["policy_rejected"] == 0
    assert 60.0 < s["asr_pct"] < 95.0
    assert simulate(200, 42) == s  # deterministic
