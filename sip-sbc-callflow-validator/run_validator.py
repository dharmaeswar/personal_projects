#!/usr/bin/env python3
"""Linux CLI: validate a synthetic SIP call flow end to end and print telemetry.

Usage: python3 run_validator.py [--calls N] [--seed S]
All traffic is synthetic and seeded; no real SBC, trunk or call data is used.
"""
import argparse
import random
import sys

from sip_sbc import Dialog, SbcPolicy, check_message, parse_message
from sip_sbc.telemetry import CallRecord, summarize

SDP = ("v=0\r\no=- 1 1 IN IP4 10.0.0.5\r\ns=-\r\nc=IN IP4 10.0.0.5\r\nt=0 0\r\n"
       "m=audio 40000 RTP/SAVP 0 8 101\r\na=crypto:1 AES_CM_128_HMAC_SHA1_80 inline:demo\r\n")


def invite(call_id: str, cseq: int = 1) -> str:
    return (f"INVITE sip:+15551234567@voice.example.net SIP/2.0\r\n"
            f"Via: SIP/2.0/TLS sbc1.example.net;branch=z9hG4bK-{call_id}\r\n"
            f"From: <sip:+15557654321@voice.example.net>;tag=ft-{call_id}\r\n"
            f"To: <sip:+15551234567@voice.example.net>\r\n"
            f"Call-ID: {call_id}\r\nCSeq: {cseq} INVITE\r\nMax-Forwards: 70\r\n"
            f"Content-Type: application/sdp\r\n\r\n{SDP}")


def response(code: int, reason: str, call_id: str, cseq: int = 1, method: str = "INVITE") -> str:
    return (f"SIP/2.0 {code} {reason}\r\n"
            f"Via: SIP/2.0/TLS sbc1.example.net;branch=z9hG4bK-{call_id}\r\n"
            f"From: <sip:+15557654321@voice.example.net>;tag=ft-{call_id}\r\n"
            f"To: <sip:+15551234567@voice.example.net>;tag=tt-{call_id}\r\n"
            f"Call-ID: {call_id}\r\nCSeq: {cseq} {method}\r\n\r\n")


def request(method: str, call_id: str, cseq: int) -> str:
    return (f"{method} sip:+15551234567@voice.example.net SIP/2.0\r\n"
            f"Via: SIP/2.0/TLS sbc1.example.net;branch=z9hG4bK-{call_id}-{method}\r\n"
            f"From: <sip:+15557654321@voice.example.net>;tag=ft-{call_id}\r\n"
            f"To: <sip:+15551234567@voice.example.net>;tag=tt-{call_id}\r\n"
            f"Call-ID: {call_id}\r\nCSeq: {cseq} {method}\r\nMax-Forwards: 70\r\n\r\n")


def simulate(calls: int, seed: int) -> dict:
    rng = random.Random(seed)
    policy = SbcPolicy()
    records, rejected = [], 0
    for i in range(calls):
        cid = f"call-{i}@sbc1.example.net"
        dialog = Dialog(cid)
        inv = parse_message(invite(cid))
        result = check_message(inv, policy)
        if not result.accepted:
            rejected += 1
            continue
        dialog.feed(inv)
        dialog.feed(parse_message(response(100, "Trying", cid)))
        dialog.feed(parse_message(response(180, "Ringing", cid)))
        roll = rng.random()
        if roll < 0.78:
            final = 200
            dialog.feed(parse_message(response(200, "OK", cid)))
            dialog.feed(parse_message(request("ACK", cid, 1)))
            dialog.feed(parse_message(request("BYE", cid, 2)))
            dialog.feed(parse_message(response(200, "OK", cid, 2, "BYE")))
        elif roll < 0.88:
            final = 486  # Busy Here
            dialog.feed(parse_message(response(486, "Busy Here", cid)))
        elif roll < 0.95:
            final = 408  # Request Timeout
            dialog.feed(parse_message(response(408, "Request Timeout", cid)))
        else:
            final = 503  # Service Unavailable
            dialog.feed(parse_message(response(503, "Service Unavailable", cid)))
        assert not dialog.errors, dialog.errors
        records.append(CallRecord(
            call_id=cid, final_code=final,
            post_dial_delay_s=round(rng.uniform(0.4, 2.8), 2),
            duration_s=round(rng.uniform(15, 600), 1) if final == 200 else 0.0,
            packet_loss_pct=round(rng.uniform(0, 3), 2),
            jitter_ms=round(rng.uniform(2, 45), 1)))
    summary = summarize(records)
    summary["policy_rejected"] = rejected
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--calls", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    s = simulate(args.calls, args.seed)
    print(f"calls={s['calls']} answered={s['answered']} ASR={s['asr_pct']}% "
          f"avg_PDD={s['avg_pdd_s']}s avg_duration={s['avg_duration_s']}s "
          f"avg_MOS={s['avg_mos']} policy_rejected={s['policy_rejected']}")
    print(f"failures by SIP code: {s['failures']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
