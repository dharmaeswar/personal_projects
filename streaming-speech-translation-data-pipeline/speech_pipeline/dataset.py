"""Dataset stage: model-ready train/eval splits and manifest.

Writes JSONL datasets (one record per processed segment) in train/eval
splits, plus a manifest carrying the seed, config, per-file record counts,
and SHA-256 hashes so a run is reproducible and auditable — the
reproducibility the role requires at petabyte/million-hour scale.
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from .config import ProcessedSegment


def _record(segment: ProcessedSegment) -> dict:
    return {
        "segment_id": segment.segment_id,
        "source_language": segment.source_language.value,
        "target_language": segment.target_language.value,
        "source_text": segment.source_text,
        "normalized_text": segment.normalized_text,
        "translated_text": segment.translated_text,
        "alignment": [
            {"word": w.word, "start_s": w.start_s, "end_s": w.end_s} for w in segment.alignment
        ],
        "chunks": segment.chunks,
        "tts_audio_bytes": segment.tts_audio_bytes,
        "tts_latency_ms": segment.tts_latency_ms,
        "quality_score": segment.quality_score,
    }


def split_train_eval(
    segments: list[ProcessedSegment], eval_fraction: float, seed: int
) -> tuple[list[ProcessedSegment], list[ProcessedSegment]]:
    """Deterministic shuffled split; eval set is the first slice."""
    shuffled = list(segments)
    random.Random(seed).shuffle(shuffled)
    n_eval = int(round(len(shuffled) * eval_fraction))
    return shuffled[n_eval:], shuffled[:n_eval]


def write_jsonl(path: Path, segments: list[ProcessedSegment]) -> str:
    """Write one JSONL file; returns its SHA-256 hex digest."""
    hasher = hashlib.sha256()
    with path.open("w", encoding="utf-8") as fh:
        for segment in segments:
            line = json.dumps(_record(segment), ensure_ascii=False)
            fh.write(line + "\n")
            hasher.update((line + "\n").encode("utf-8"))
    return hasher.hexdigest()


def write_manifest(path: Path, manifest: dict) -> None:
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
