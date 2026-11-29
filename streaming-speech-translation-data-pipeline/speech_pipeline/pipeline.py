"""Pipeline orchestrator: ingest -> align -> normalize -> segment ->
translate -> synthesize -> quality, in batch or streaming mode.

Streaming mode mirrors Spark Structured Streaming micro-batches: the
corpus is processed in N micro-batches with a checkpoint (last processed
segment id) recorded after each one, so a restart resumes instead of
reprocessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .alignment import align
from .config import Language, PipelineConfig, ProcessedSegment, SpeechSegment
from .dataset import split_train_eval, write_jsonl, write_manifest
from .ingest import generate_segments, validate_raw
from .normalize import inverse_normalize_text, normalize_text
from .quality import QualityReport, score_segment, summarize
from .segment import segment_alignment
from .translate import LlmTranslationClient
from .tts import GpuPoolStats, GpuTtsPool
from pathlib import Path


@dataclass
class PipelineResult:
    processed: list[ProcessedSegment] = field(default_factory=list)
    quality: QualityReport | None = None
    gpu_stats: GpuPoolStats | None = None
    llm_calls: int = 0
    llm_retries: int = 0
    ingested: int = 0
    ingest_rejected: int = 0
    checkpoints: list[str] = field(default_factory=list)
    train_path: str = ""
    eval_path: str = ""
    manifest_path: str = ""


def _process_batch(
    segments: list[SpeechSegment],
    config: PipelineConfig,
    llm: LlmTranslationClient,
    gpu: GpuTtsPool,
) -> list[ProcessedSegment]:
    processed: list[ProcessedSegment] = []
    # Batch translation first (amortizes API round trips), then batch TTS.
    normalized = [normalize_text(s.transcript, s.language.value) for s in segments]
    translations = llm.translate_batch(normalized, segments[0].language, config.target_language) if segments else []
    tts_inputs = [inverse_normalize_text(t, config.target_language.value) for t in translations]
    tts_results = gpu.synthesize(tts_inputs)

    for segment, norm, translation, tts in zip(segments, normalized, translations, tts_results):
        alignment = align(segment)
        chunks = segment_alignment(alignment, config.chunk_max_s)
        score, passed, reasons = score_segment(
            alignment=alignment,
            duration_s=segment.duration_s,
            normalized_text=norm,
            translated_text=translation,
            tts_audio_bytes=tts.audio_bytes,
            config=config,
        )
        processed.append(
            ProcessedSegment(
                segment_id=segment.segment_id,
                source_language=segment.language,
                target_language=config.target_language,
                source_text=segment.transcript,
                normalized_text=norm,
                translated_text=translation,
                alignment=alignment,
                chunks=chunks,
                tts_audio_bytes=tts.audio_bytes,
                tts_latency_ms=tts.latency_ms,
                quality_score=score,
                quality_pass=passed,
                rejection_reasons=reasons,
            )
        )
    return processed


def run_pipeline(config: PipelineConfig, out_dir: str | Path) -> PipelineResult:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    llm = LlmTranslationClient(
        max_requests_per_second=config.llm_max_requests_per_second,
        max_retries=config.llm_max_retries,
    )
    gpu = GpuTtsPool(workers=config.gpu_workers, batch_size=config.gpu_batch_size)

    raw = generate_segments(config)
    result = PipelineResult(ingested=len(raw))

    # Ingest validation: drop bad raw records with reasons, like a
    # dead-letter queue in production.
    valid: list[SpeechSegment] = []
    for segment in raw:
        if validate_raw(segment, config):
            result.ingest_rejected += 1
        else:
            valid.append(segment)

    # Per-language batches keep one source language per LLM batch call.
    by_language: dict[Language, list[SpeechSegment]] = {}
    for segment in valid:
        by_language.setdefault(segment.language, []).append(segment)

    processed: list[ProcessedSegment] = []
    if config.mode == "stream":
        # Micro-batches: split each language group across N checkpoints.
        for lang, group in sorted(by_language.items(), key=lambda kv: kv[0].value):
            size = max(1, len(group) // config.stream_micro_batches)
            for i in range(0, len(group), size):
                micro = group[i : i + size]
                processed.extend(_process_batch(micro, config, llm, gpu))
                result.checkpoints.append(micro[-1].segment_id)
    else:
        for lang in sorted(by_language, key=lambda l: l.value):
            processed.extend(_process_batch(by_language[lang], config, llm, gpu))

    passed = [p for p in processed if p.quality_pass]
    result.processed = processed
    result.quality = summarize(
        [(p.quality_score, p.quality_pass, p.rejection_reasons) for p in processed]
    )
    result.gpu_stats = gpu.stats()
    result.llm_calls = llm.calls
    result.llm_retries = llm.retries

    train, eval_set = split_train_eval(passed, config.eval_fraction, config.seed)
    train_path = out / "train.jsonl"
    eval_path = out / "eval.jsonl"
    train_hash = write_jsonl(train_path, train)
    eval_hash = write_jsonl(eval_path, eval_set)
    result.train_path = str(train_path)
    result.eval_path = str(eval_path)

    manifest = {
        "seed": config.seed,
        "mode": config.mode,
        "target_language": config.target_language.value,
        "ingested": result.ingested,
        "ingest_rejected": result.ingest_rejected,
        "processed": len(processed),
        "passed_quality": len(passed),
        "train_records": len(train),
        "eval_records": len(eval_set),
        "train_sha256": train_hash,
        "eval_sha256": eval_hash,
        "llm_calls": result.llm_calls,
        "llm_retries": result.llm_retries,
        "gpu": {
            "workers": config.gpu_workers,
            "batches": result.gpu_stats.total_batches,
            "utilization": result.gpu_stats.utilization,
            "avg_latency_ms": result.gpu_stats.avg_latency_ms,
            "throughput_texts_per_sec": result.gpu_stats.throughput_texts_per_sec,
        },
        "quality": {
            "pass_rate": result.quality.pass_rate,
            "mean_score": result.quality.mean_score,
            "rejection_counts": result.quality.rejection_counts,
        },
        "checkpoints": result.checkpoints,
    }
    manifest_path = out / "manifest.json"
    write_manifest(manifest_path, manifest)
    result.manifest_path = str(manifest_path)
    return result
