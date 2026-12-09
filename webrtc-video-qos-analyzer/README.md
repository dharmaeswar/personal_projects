# WebRTC Video QoS Analyzer

A Python toolkit that models the checks a real-time web media team runs
on WebRTC video: SDP offer/answer validation, packet-level QoS analysis
(RFC 3550 jitter, loss, freezes), simulcast / adaptive-bitrate decisions
and a data-driven QoS regression report.

Built as the role project for Zoom's **WebRTC Video Engineer (R19770-1)**
application, whose description calls out exactly this work: robust
WebRTC media flows, SDP negotiation, ICE/STUN/TURN, simulcast, packet
switch architecture, adaptive bitrate and congestion control, codec
compatibility (H.264, VP8/VP9, AV1), QoS monitoring, failover metrics and
data-driven quality-regression analysis.

All traces are synthetic and seeded. No real libwebrtc code, browser,
media server or Zoom system is used, and nothing here describes real
customer traffic or a production pipeline. The author has no production
WebRTC experience; that gap is stated plainly in the application notes.
Standard library only at runtime (pytest is the only dev dependency).

## Runs locally

```bash
python -m pytest tests/ -q
python run_analysis.py --loss 0.01 --jitter 5 --out data
```

## What it does

| Module | Role duty it maps to |
|---|---|
| `webrtc_qos/sdp.py` | **SDP negotiation** — parse offer/answer, codecs (H.264/VP8/VP9/AV1), ICE ufrag/pwd, DTLS fingerprint, direction, simulcast/rid; validate an answer against its offer (dropped codecs, missing ICE/DTLS, rejected sections) |
| `webrtc_qos/rtp.py` | **RTP traces** — seeded 90 kHz packet streams with frame boundaries (marker bits); injects loss, jitter and freezes with known ground truth |
| `webrtc_qos/metrics.py` | **QoS monitoring** — RFC 3550 interarrival jitter, packet-loss fraction, bitrate, frame rate, freeze detection from marker gaps |
| `webrtc_qos/abr.py` | **Adaptive bitrate / congestion control** — GCC-style AIMD controller over a seeded bandwidth trace with a congestion dip; simulcast layer selection (low 250 / mid 900 / high 2500 kbps) |
| `webrtc_qos/report.py` | **Quality-regression report** — pass/fail summary of each metric against thresholds, written as JSON + CSV |
| `webrtc_qos/eval.py` | **Streaming-protocol evaluation framework** — scores WebRTC / MoQ / HLS / DASH against application requirements (latency, loss resilience, jitter, variable networks, scale, interactivity) with a weighted score and FIT / MARGINAL / NOT FIT verdict, written as JSON + CSV |

## Uber Streaming Platform update (Dec 9, 2026)

Built for Uber's **Software Engineer II, Streaming Platform (305660)**,
whose JD asks for "an automated evaluation framework to assess streaming
protocols and platforms against application requirements and operational
needs". `webrtc_qos/eval.py` is that framework: each protocol carries
typical reference values (latency, jitter, loss resilience — textbook /
vendor-documented ballparks, not measurements of a real system), and
`evaluate()` / `evaluate_all()` score a protocol against a stated
requirement set. Two seeded requirement sets ship with it:

- `av-telemetry` — AV connectivity over variable client networks:
  max 500 ms latency, survive 5% loss, max 30 ms jitter, interactive.
  WebRTC and MoQ score FIT (1.00); HLS and DASH are NOT FIT (latency,
  jitter, interactivity fail).
- `live-event-broadcast` — one-way broadcast at 500k scale, 10 s latency
  budget: HLS and DASH score FIT; WebRTC is MARGINAL (scale check fails).

```bash
python -m pytest tests/test_eval.py -q   # 12 tests
```

## Seeded runs (synthetic inputs, not measurements of a real system)

Clean run (`--loss 0 --jitter 0`, 300 frames, seed 42): 0 packets lost,
0.0 ms jitter, 30.10 fps, 0 freezes — all 5 regression checks pass.

Default run (`--loss 0.01 --jitter 5`, seed 42): 26 packets lost of
2,400 (1.08% loss), 3.3 ms jitter, 29.87 fps, 0 freezes — all 5 checks
pass. Lossy run (`--loss 0.10`, seed 11): 240 packets lost (10.00%
loss) — the loss check fails and the overall report is FAIL, which is
the point of the report.

ABR run (60 s, congestion dip seconds 20–40 at 600 kbps): the controller
drops from the high simulcast layer to low during the dip and recovers
to high after it; layer use is 28 s high / 14 s mid / 18 s low.

## Honesty notes

- This project MODELS WebRTC protocol logic from scratch (SDP parsing,
  RTP sequencing, RFC 3550 jitter math, AIMD control). Dharma has not
  shipped production WebRTC code, modified libwebrtc/Chromium, or run a
  real media server — that gap is flagged in the application notes, not
  claimed here.
- No real codec work: H.264/VP8/VP9/AV1 appear only as SDP codec names
  and negotiation checks, not as encoded video.
- No real network capture: traces are generated, not pcap files, and
  the ABR bandwidth series is synthetic.
