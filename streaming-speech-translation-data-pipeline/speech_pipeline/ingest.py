"""Ingest stage: raw multilingual speech segments.

Mirrors a streaming ingest source (Kafka / Kinesis / object-store drop)
that hands the pipeline raw segments with a language tag, a transcript,
and a duration. Data here is synthetic and seeded for reproducibility.
"""

from __future__ import annotations

import hashlib
import random

from .config import SOURCE_SENTENCES, Language, PipelineConfig, SpeechSegment


def _audio_bytes(segment_id: str, seed: int) -> bytes:
    """Deterministic stand-in for a waveform payload."""
    digest = hashlib.sha256(f"{seed}:{segment_id}".encode()).digest()
    return digest * 4  # 128 bytes, stable per segment


def generate_segments(config: PipelineConfig) -> list[SpeechSegment]:
    """Generate the raw corpus for one run, newest-first by segment id."""
    rng = random.Random(config.seed)
    segments: list[SpeechSegment] = []
    for lang in config.languages:
        sentences = SOURCE_SENTENCES[lang]
        for i in range(config.segments_per_language):
            text = sentences[i % len(sentences)]
            # Duration scales with word count, like real speech (~0.45 s/word).
            words = len(text.split())
            duration = round(words * 0.45 + rng.uniform(0.2, 1.5), 2)
            segment_id = f"{lang.value}-{i:03d}"
            segments.append(
                SpeechSegment(
                    segment_id=segment_id,
                    language=lang,
                    transcript=text,
                    duration_s=duration,
                    audio=_audio_bytes(segment_id, config.seed),
                )
            )
    return segments


def validate_raw(segment: SpeechSegment, config: PipelineConfig) -> list[str]:
    """Cheap ingest-time checks; returns rejection reasons (empty = ok)."""
    reasons: list[str] = []
    if not segment.transcript.strip():
        reasons.append("empty-transcript")
    if segment.duration_s < config.min_segment_s:
        reasons.append("too-short")
    if segment.duration_s > config.max_segment_s:
        reasons.append("too-long")
    if not segment.audio:
        reasons.append("missing-audio")
    return reasons
