"""Demo: generate a 50-frame synthetic dataset and print its gate report.

Usage: python run_pipeline.py [--frames N] [--seed N] [--out-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import sys

from synthdata.pipeline import run_pipeline
from synthdata.scene import SceneConfig


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", default="output/synth-sim-v1")
    args = parser.parse_args(argv)

    result = run_pipeline(
        n_frames=args.frames,
        seed=args.seed,
        config=SceneConfig(),
        out_dir=args.out_dir,
    )
    gate = result["gate"]
    report = gate["report"]
    print(f"frames: {report['n_frames']}")
    print(f"invalid frames: {len(gate['invalid_frames'])}")
    print(f"drift flags: {len(gate['drift'])}")
    print("class pixel share:")
    print(json.dumps(report["class_pixel_share"], indent=2))
    print("weather:", report["weather_counts"])
    print("lighting:", report["lighting_counts"])
    print("depth (m):", report["depth_m"])
    print(f"exported to {args.out_dir} (manifest: {result['manifest']['dataset_version']})")
    return 0 if not gate["invalid_frames"] else 1


if __name__ == "__main__":
    sys.exit(main())
