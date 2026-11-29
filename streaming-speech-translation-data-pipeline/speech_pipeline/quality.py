"""Data quality & observability stage.

Automated validation, filtering heuristics, and quality metrics — the
"high-signal training corpora" step. Each processed segment gets a
quality score in [0, 1] and a pass/fail gate; failures carry explicit
rejection reasons so the corpus can be audited instead of silently
dropping data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .alignment import alignment_coverage
from .config import AlignedWord, PipelineConfig


@dataclass
class QualityReport:
    total: int
    passed: int
    rejected: int
    pass_rate: float
    mean_score: float
    rejection_counts: dict[str, int] = field(default_factory=dict)


def score_segment(
    *,
    alignment: list[AlignedWord],
    duration_s: float,
    normalized_text: str,
    translated_text: str,
    tts_audio_bytes: int,
    config: PipelineConfig,
) -> tuple[float, bool, list[str]]:
    """Score one processed segment; returns (score, pass, reasons)."""
    reasons: list[str] = []
    coverage = alignment_coverage(alignment, duration_s)
    if coverage < config.min_alignment_coverage:
        reasons.append(f"low-alignment-coverage:{coverage:.2f}")
    if not normalized_text.strip():
        reasons.append("empty-normalized-text")
    if not translated_text.strip():
        reasons.append("empty-translation")
    if tts_audio_bytes <= 0:
        reasons.append("missing-tts-audio")
    if len(normalized_text.split()) < 3:
        reasons.append("too-few-words")

    # Score: weighted mix of coverage and completeness signals.
    word_signal = 1.0 if len(normalized_text.split()) >= 3 else 0.4
    translation_signal = 1.0 if translated_text.strip() else 0.0
    audio_signal = 1.0 if tts_audio_bytes > 0 else 0.0
    score = round(0.5 * coverage + 0.2 * word_signal + 0.15 * translation_signal + 0.15 * audio_signal, 4)
    passed = score >= config.min_quality_score and not reasons
    return score, passed, reasons


def summarize(scores: list[tuple[float, bool, list[str]]]) -> QualityReport:
    total = len(scores)
    passed = sum(1 for _, ok, _ in scores if ok)
    counts: dict[str, int] = {}
    for _, _, reasons in scores:
        for reason in reasons:
            key = reason.split(":")[0]
            counts[key] = counts.get(key, 0) + 1
    mean = round(sum(s for s, _, _ in scores) / total, 4) if total else 0.0
    return QualityReport(
        total=total,
        passed=passed,
        rejected=total - passed,
        pass_rate=round(passed / total, 4) if total else 0.0,
        mean_score=mean,
        rejection_counts=counts,
    )
