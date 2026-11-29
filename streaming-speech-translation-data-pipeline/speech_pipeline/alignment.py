"""Forced alignment stage.

Mirrors a forced-alignment model (e.g. wav2vec2 / WhisperX alignment)
that maps each word of the transcript to a time span inside the audio.
The simulation allocates time proportionally to word length, which keeps
the same contract — every word gets [start, end) inside [0, duration] —
and the same failure mode: words that cannot be placed lower coverage.
"""

from __future__ import annotations

from .config import AlignedWord, SpeechSegment


def align(segment: SpeechSegment) -> list[AlignedWord]:
    """Word-level alignment for one segment."""
    words = segment.transcript.split()
    if not words or segment.duration_s <= 0:
        return []
    weights = [max(len(w), 1) for w in words]
    total = sum(weights)
    aligned: list[AlignedWord] = []
    cursor = 0.0
    for word, weight in zip(words, weights):
        span = segment.duration_s * weight / total
        aligned.append(AlignedWord(word=word, start_s=round(cursor, 3), end_s=round(cursor + span, 3)))
        cursor += span
    # Fix float drift so the last word ends exactly at the segment end.
    if aligned:
        aligned[-1].end_s = round(segment.duration_s, 3)
    return aligned


def alignment_coverage(alignment: list[AlignedWord], duration_s: float) -> float:
    """Fraction of the audio covered by aligned words (0..1)."""
    if duration_s <= 0 or not alignment:
        return 0.0
    covered = sum(max(w.end_s - w.start_s, 0.0) for w in alignment)
    return round(min(covered / duration_s, 1.0), 4)
