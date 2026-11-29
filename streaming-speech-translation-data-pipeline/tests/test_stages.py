"""Tests for ingest, alignment, normalization, and segmentation."""

from speech_pipeline.alignment import align, alignment_coverage
from speech_pipeline.config import Language, PipelineConfig, SpeechSegment
from speech_pipeline.ingest import generate_segments, validate_raw
from speech_pipeline.normalize import inverse_normalize_text, normalize_text
from speech_pipeline.segment import segment_alignment


def test_generate_segments_is_deterministic():
    cfg = PipelineConfig(seed=7, segments_per_language=2)
    first = generate_segments(cfg)
    second = generate_segments(cfg)
    assert [s.segment_id for s in first] == [s.segment_id for s in second]
    assert [s.transcript for s in first] == [s.transcript for s in second]
    assert len(first) == 8  # 4 languages x 2


def test_validate_raw_rejects_bad_segments():
    cfg = PipelineConfig()
    assert validate_raw(SpeechSegment("x", Language.EN, "", 5.0, b"a"), cfg) == ["empty-transcript"]
    assert "too-short" in validate_raw(SpeechSegment("x", Language.EN, "hi", 0.2, b"a"), cfg)
    assert "too-long" in validate_raw(SpeechSegment("x", Language.EN, "hi", 99.0, b"a"), cfg)
    assert validate_raw(SpeechSegment("x", Language.EN, "hello world", 5.0, b"a"), cfg) == []


def test_alignment_covers_full_duration_in_word_order():
    seg = SpeechSegment("en-000", Language.EN, "hello good morning world", 10.0, b"a")
    aligned = align(seg)
    assert [w.word for w in aligned] == ["hello", "good", "morning", "world"]
    assert aligned[0].start_s == 0.0
    assert aligned[-1].end_s == 10.0
    for prev, cur in zip(aligned, aligned[1:]):
        assert prev.end_s <= cur.start_s + 1e-9
    assert alignment_coverage(aligned, 10.0) == 1.0
    assert alignment_coverage([], 10.0) == 0.0


def test_normalize_expands_number_words_and_strips_punctuation():
    assert normalize_text("Hello, good morning!", "en") == "hello good morning"
    assert normalize_text("The train leaves at nine o'clock.", "en") == "the train leaves at 9 o'clock"
    assert normalize_text("El tren sale a las nueve.", "es") == "el tren sale a las 9"


def test_inverse_normalize_restores_written_form():
    assert inverse_normalize_text("el tren sale de la estacion", "es") == "El tren sale de la estación."
    assert inverse_normalize_text("hello world", "en") == "Hello world."


def test_segmentation_respects_max_chunk_and_word_boundaries():
    seg = SpeechSegment("en-000", Language.EN, "one two three four five six seven eight", 40.0, b"a")
    aligned = align(seg)
    chunks = segment_alignment(aligned, chunk_max_s=10.0)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk["end_s"] - chunk["start_s"] <= 10.0 + 1e-9
    joined = " ".join(c["text"] for c in chunks)
    assert joined == seg.transcript
