# SIP / SBC Call-Flow Validator

A Python toolkit that models the checks a voice-platform engineer runs on
SIP session-control traffic at a Session Border Controller (SBC): parse SIP
requests/responses, track the dialog state machine for a Call-ID, enforce
SBC policy (allowed methods, TLS transport, SRTP media, topology-hiding
header stripping, trunk routing), and report call telemetry (answer-seizure
ratio, post-dial delay, failure causes by SIP code, MOS estimate).

Built as the role project for T-Mobile's **Engineer, Software – Oracle SBC &
Voice Platforms (REQ381387-1)** application, whose description calls out
Oracle/Acme SBC configuration, SIP/VoIP troubleshooting, Linux, secure
signaling (TLS/SRTP), and telemetry/observability for voice platforms.

All traffic is synthetic and seeded. No real Oracle/Acme SBC, NetScout,
trunk or customer call data is used, and nothing here describes a production
voice platform. The author has no production SBC/SIP experience; that gap is
stated plainly in the application notes. Standard library only at runtime
(pytest is the only dev dependency); runs on Linux from the command line.

## Runs locally

```bash
python -m pytest tests/ -q
python3 run_validator.py --calls 200 --seed 42
```

## What it does

| Module | Role duty it maps to |
|---|---|
| `sip_sbc/message.py` | RFC 3261 SIP parsing: method/status, Call-ID, CSeq, tags, Via transport/branch |
| `sip_sbc/dialog.py` | Dialog state machine (Trying → Proceeding → Confirmed → Terminated), illegal-transition flags |
| `sip_sbc/policy.py` | SBC policy: allowed methods, TLS-only signaling, SRTP (RTP/SAVP) media, header stripping, next-hop trunk |
| `sip_sbc/telemetry.py` | ASR, post-dial delay, duration, failure breakdown by SIP code, MOS estimate from loss/jitter |
| `run_validator.py` | Seeded end-to-end simulation of INVITE → 180 → 200/486/408/503 → ACK/BYE flows |

Distinct from the sibling projects in this repo: `webrtc-video-qos-analyzer`
covers WebRTC SDP/media QoS, and `voice-intelligence-api` covers call
transcription analytics; this one covers SIP signaling and SBC session
control.
