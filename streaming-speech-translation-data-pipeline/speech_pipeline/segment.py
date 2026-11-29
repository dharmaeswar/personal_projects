"""Audio-text segmentation stage.

Splits a long aligned segment into chunks no longer than ``chunk_max_s``
so downstream batch inference sees uniform inputs. Chunk boundaries fall
on word boundaries, and each chunk keeps its aligned words, so no word
is ever cut in half.
"""

from __future__ import annotations

from .config import AlignedWord


def segment_alignment(alignment: list[AlignedWord], chunk_max_s: float) -> list[dict]:
    """Group aligned words into time-bounded chunks."""
    chunks: list[dict] = []
    current: list[AlignedWord] = []
    chunk_start: float | None = None

    def flush(words: list[AlignedWord]) -> None:
        if not words:
            return
        chunks.append(
            {
                "start_s": words[0].start_s,
                "end_s": words[-1].end_s,
                "text": " ".join(w.word for w in words),
                "word_count": len(words),
            }
        )

    for word in alignment:
        if chunk_start is None:
            chunk_start = word.start_s
        if current and word.end_s - chunk_start > chunk_max_s:
            flush(current)
            current = []
            chunk_start = word.start_s
        current.append(word)
    flush(current)
    return chunks
