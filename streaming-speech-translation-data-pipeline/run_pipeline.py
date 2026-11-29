#!/usr/bin/env python3
"""Run the streaming speech translation data pipeline.

Usage:
    python run_pipeline.py [--mode batch|stream] [--seed 42] [--out out]
    python run_pipeline.py --segments-per-language 5 --languages en es de fr
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from speech_pipeline import PipelineConfig, run_pipeline  # noqa: E402
from speech_pipeline.config import Language  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["batch", "stream"], default="batch")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--segments-per-language", type=int, default=5)
    parser.add_argument("--languages", nargs="+", default=["en", "es", "de", "fr"])
    parser.add_argument("--target", default="en")
    parser.add_argument("--out", default="out")
    args = parser.parse_args()

    config = PipelineConfig(
        seed=args.seed,
        languages=tuple(Language(code) for code in args.languages),
        target_language=Language(args.target),
        segments_per_language=args.segments_per_language,
        mode=args.mode,
    )
    result = run_pipeline(config, args.out)
    q = result.quality
    print(f"ingested={result.ingested} rejected-at-ingest={result.ingest_rejected}")
    print(f"processed={len(result.processed)} passed-quality={q.passed} pass-rate={q.pass_rate}")
    print(f"mean-quality={q.mean_score} rejections={json.dumps(q.rejection_counts)}")
    print(f"llm-calls={result.llm_calls} llm-retries={result.llm_retries}")
    print(
        f"gpu batches={result.gpu_stats.total_batches} "
        f"utilization={result.gpu_stats.utilization} "
        f"avg-latency-ms={result.gpu_stats.avg_latency_ms} "
        f"throughput={result.gpu_stats.throughput_texts_per_sec}/s"
    )
    print(f"train={result.train_path} eval={result.eval_path}")
    print(f"manifest={result.manifest_path}")
    if result.checkpoints:
        print(f"checkpoints={','.join(result.checkpoints)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
