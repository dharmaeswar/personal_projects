"""Run the WebRTC video QoS analysis end to end and print a summary.

Generates a seeded RTP trace, computes RFC 3550 QoS metrics, runs the
adaptive-bitrate simulation over a seeded bandwidth trace, and writes a
pass/fail regression report (JSON + CSV) to the output directory.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from webrtc_qos.abr import AbrConfig, run_abr
from webrtc_qos.metrics import compute_metrics
from webrtc_qos.report import check_metrics, write_report
from webrtc_qos.rtp import TraceConfig, generate_trace


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loss", type=float, default=0.01)
    parser.add_argument("--jitter", type=float, default=5.0)
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()

    cfg = TraceConfig(
        n_frames=args.frames,
        loss_rate=args.loss,
        jitter_ms=args.jitter,
        seed=args.seed,
    )
    packets = generate_trace(cfg)
    metrics = compute_metrics(packets)
    checks = check_metrics(metrics)
    summary = write_report(metrics, checks, args.out, run_name="webrtc-qos-run")

    abr_steps = run_abr(AbrConfig())
    layer_counts: dict[str, int] = {}
    for step in abr_steps:
        layer_counts[step.layer] = layer_counts.get(step.layer, 0) + 1
    (args.out / "abr_trace.json").write_text(
        json.dumps(
            [
                {
                    "second": s.second,
                    "bandwidth_kbps": s.bandwidth_kbps,
                    "estimated_kbps": s.estimated_kbps,
                    "target_kbps": s.target_kbps,
                    "layer": s.layer,
                }
                for s in abr_steps
            ],
            indent=2,
        )
    )
    summary["abr_layer_seconds"] = layer_counts
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
