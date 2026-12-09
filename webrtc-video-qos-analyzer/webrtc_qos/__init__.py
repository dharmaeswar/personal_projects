"""WebRTC video QoS analyzer: SDP validation, RTP/RTCP QoS metrics,
adaptive-bitrate simulation and pass/fail regression reporting.

Built as the role project for Zoom's WebRTC Video Engineer (R19770-1)
application. It models, in pure Python, the checks a real-time web media
team runs: SDP offer/answer validation, packet-level QoS analysis
(RFC 3550 jitter, loss, freezes), simulcast / adaptive-bitrate decisions
and a data-driven QoS regression report.

Updated Dec 9, 2026 for Uber's Software Engineer II, Streaming Platform
(305660): adds `eval.py`, an automated streaming-protocol evaluation
framework (WebRTC / MoQ / HLS / DASH) scored against application
requirements — the evaluation duty in that JD.

This is NOT real libwebrtc, not a real media server and not a browser
client: it models the protocol logic (SDP parsing, RTP sequencing,
jitter/loss math, ABR control) in portable Python so the logic can be
built, tested and reviewed on any machine. All traces are synthetic and
seeded. Nothing here describes a real Zoom system, real customer traffic
or a production media pipeline. The author's record has no production
WebRTC experience; that gap is stated plainly in the application notes.
Standard library only at runtime (pytest is the only dev dependency).
"""

__all__ = ["sdp", "rtp", "metrics", "abr", "report", "eval"]
