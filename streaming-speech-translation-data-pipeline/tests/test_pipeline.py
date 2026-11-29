"""Tests for the LLM client, GPU TTS pool, quality gates, and the full pipeline."""

import json
import time
from pathlib import Path

import pytest

from speech_pipeline.config import Language, PipelineConfig
from speech_pipeline.pipeline import run_pipeline
from speech_pipeline.quality import score_segment, summarize
from speech_pipeline.translate import LlmTranslationClient, RateLimitExceeded, TransientApiError
from speech_pipeline.tts import GpuTtsPool


def test_llm_translates_with_lexicon_and_returns_source_when_same_language():
    client = LlmTranslationClient()
    assert client.translate("hello good morning", Language.EN, Language.ES) == "hola bueno manana"
    assert client.translate("hello good morning", Language.EN, Language.EN) == "hello good morning"


def test_llm_retries_transient_failure_then_succeeds():
    key = "en->es:hello good morning"
    client = LlmTranslationClient(max_retries=3, fail_first={key})
    out = client.translate("hello good morning", Language.EN, Language.ES)
    assert out == "hola bueno manana"
    assert client.retries == 1
    assert client.calls == 2


def test_llm_rate_limit_blocks_when_bucket_empty():
    client = LlmTranslationClient(max_requests_per_second=1)
    client.bucket.tokens = 0.0
    client.bucket.last_refill = time.monotonic()
    with pytest.raises(RateLimitExceeded):
        client.bucket.acquire()


def test_gpu_pool_batches_and_reports_utilization():
    pool = GpuTtsPool(workers=2, batch_size=2)
    results = pool.synthesize(["hello world", "good morning", "thank you", "please wait", "today"])
    assert len(results) == 5
    assert all(r.audio_bytes > 0 for r in results)
    stats = pool.stats()
    assert stats.total_batches == 3
    assert stats.total_texts == 5
    assert 0.0 < stats.utilization <= 1.0
    assert stats.throughput_texts_per_sec > 0


def test_quality_gate_rejects_low_coverage_and_empty_translation():
    cfg = PipelineConfig()
    score, passed, reasons = score_segment(
        alignment=[], duration_s=10.0, normalized_text="hello world today",
        translated_text="", tts_audio_bytes=1000, config=cfg,
    )
    assert not passed
    assert any(r.startswith("low-alignment-coverage") for r in reasons)
    assert "empty-translation" in reasons
    assert score < cfg.min_quality_score


def test_quality_summary_counts_rejections():
    report = summarize([(0.9, True, []), (0.4, False, ["low-alignment-coverage:0.10"]), (0.5, False, ["empty-translation"])])
    assert report.total == 3
    assert report.passed == 1
    assert report.rejection_counts == {"low-alignment-coverage": 1, "empty-translation": 1}


def test_full_pipeline_batch_mode_produces_train_eval_and_manifest(tmp_path: Path):
    cfg = PipelineConfig(seed=42, segments_per_language=3, mode="batch")
    result = run_pipeline(cfg, tmp_path)
    assert result.ingested == 12
    assert result.ingest_rejected == 0
    assert result.quality.pass_rate == 1.0
    assert result.llm_calls == 12
    train = [json.loads(line) for line in (tmp_path / "train.jsonl").read_text().splitlines()]
    eval_rows = [json.loads(line) for line in (tmp_path / "eval.jsonl").read_text().splitlines()]
    assert len(train) + len(eval_rows) == 12
    assert len(eval_rows) == 2  # 20% of 12
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["train_records"] == len(train)
    assert manifest["eval_records"] == len(eval_rows)
    assert manifest["seed"] == 42
    # Every record carries alignment, chunks, translation, and TTS output.
    for row in train + eval_rows:
        assert row["alignment"]
        assert row["chunks"]
        assert row["translated_text"]
        assert row["tts_audio_bytes"] > 0
        assert row["quality_score"] >= 0.70


def test_full_pipeline_stream_mode_records_checkpoints(tmp_path: Path):
    cfg = PipelineConfig(seed=42, segments_per_language=4, mode="stream", stream_micro_batches=2)
    result = run_pipeline(cfg, tmp_path)
    assert result.ingested == 16
    assert len(result.checkpoints) == 8  # 4 languages x 2 micro-batches
    assert result.quality.pass_rate == 1.0


def test_full_pipeline_is_reproducible(tmp_path: Path):
    cfg = PipelineConfig(seed=99, segments_per_language=3, mode="batch")
    first = run_pipeline(cfg, tmp_path / "a")
    second = run_pipeline(cfg, tmp_path / "b")
    first_manifest = json.loads((tmp_path / "a" / "manifest.json").read_text())
    second_manifest = json.loads((tmp_path / "b" / "manifest.json").read_text())
    assert first_manifest["train_sha256"] == second_manifest["train_sha256"]
    assert first_manifest["eval_sha256"] == second_manifest["eval_sha256"]
