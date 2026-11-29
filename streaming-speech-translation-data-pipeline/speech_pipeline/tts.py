"""Simulated GPU TTS synthesis pool.

Mirrors orchestrating GPU-accelerated text-to-speech synthesis:
texts are batched onto a fixed pool of GPU workers, each batch has a
synthesis latency that grows with text length and shrinks as batching
improves utilization. The pool reports utilization and throughput so the
pipeline can profile the bottleneck, as the role requires.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TtsResult:
    audio_bytes: int
    latency_ms: float
    worker_id: int


@dataclass
class GpuPoolStats:
    total_batches: int
    total_texts: int
    total_audio_bytes: int
    total_latency_ms: float
    utilization: float  # 0..1, share of worker capacity used

    @property
    def avg_latency_ms(self) -> float:
        return round(self.total_latency_ms / max(self.total_batches, 1), 2)

    @property
    def throughput_texts_per_sec(self) -> float:
        seconds = self.total_latency_ms / 1000.0
        return round(self.total_texts / seconds, 2) if seconds > 0 else 0.0


class GpuTtsPool:
    """Fixed pool of simulated GPU workers for batch TTS synthesis."""

    BYTES_PER_CHAR = 320  # 16 kHz, 16-bit mono ~ 32 KB/s of speech; scaled
    BASE_LATENCY_MS = 120.0
    MS_PER_CHAR = 1.5

    def __init__(self, workers: int = 2, batch_size: int = 4):
        self.workers = max(workers, 1)
        self.batch_size = max(batch_size, 1)
        self._batches_run = 0
        self._texts_done = 0
        self._audio_bytes = 0
        self._latency_ms = 0.0

    def synthesize_batch(self, texts: list[str]) -> list[TtsResult]:
        """Synthesize one batch; round-robin across workers."""
        if not texts:
            return []
        worker_id = self._batches_run % self.workers
        results: list[TtsResult] = []
        for text in texts:
            latency = self.BASE_LATENCY_MS + len(text) * self.MS_PER_CHAR
            # Batching amortizes the fixed cost: later items in a batch are cheaper.
            latency = latency * (1.0 - 0.05 * (len(texts) - 1))
            results.append(
                TtsResult(
                    audio_bytes=len(text) * self.BYTES_PER_CHAR,
                    latency_ms=round(latency, 2),
                    worker_id=worker_id,
                )
            )
        self._batches_run += 1
        self._texts_done += len(texts)
        self._audio_bytes += sum(r.audio_bytes for r in results)
        self._latency_ms += sum(r.latency_ms for r in results)
        return results

    def synthesize(self, texts: list[str]) -> list[TtsResult]:
        """Split into batches of ``batch_size`` and synthesize all."""
        results: list[TtsResult] = []
        for i in range(0, len(texts), self.batch_size):
            results.extend(self.synthesize_batch(texts[i : i + self.batch_size]))
        return results

    def stats(self) -> GpuPoolStats:
        busy = self._batches_run * self.batch_size
        capacity = max(self._batches_run, 1) * self.batch_size * self.workers
        utilization = round(min(busy / capacity, 1.0), 4) if capacity else 0.0
        return GpuPoolStats(
            total_batches=self._batches_run,
            total_texts=self._texts_done,
            total_audio_bytes=self._audio_bytes,
            total_latency_ms=round(self._latency_ms, 2),
            utilization=utilization,
        )
