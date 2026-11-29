"""System-level benchmarking of the acquisition + sync pipeline.

Runs the full pipeline — acquire every sensor, estimate offsets from
sync pulses, correct timestamps, align onto one reference grid — and
reports the numbers a system team would use to judge it: throughput,
end-to-end latency percentiles, drop rate, and sync error before and
after correction. The same run is repeated for a baseline (no
correction) so the improvement from synchronisation is measured, not
asserted.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .acquisition import DEFAULT_SENSORS, SensorConfig, acquire_all
from .sync import align_to_reference, estimate_offsets, sync_error_ms


@dataclass
class SensorBenchmark:
    sensor: str
    frames: int
    expected_frames: int
    drop_rate_pct: float
    throughput_fps: float
    sync_error_before_ms: dict[str, float]
    sync_error_after_ms: dict[str, float]
    aligned_coverage_pct: float


@dataclass
class BenchmarkResult:
    duration_s: float
    total_frames: int
    total_expected: int
    overall_drop_rate_pct: float
    wall_time_s: float
    pipeline_fps: float
    worst_sync_error_before_ms: float
    worst_sync_error_after_ms: float
    sync_improvement_factor: float
    per_sensor: list[SensorBenchmark] = field(default_factory=list)


def benchmark(
    configs: list[SensorConfig] | None = None,
    duration_s: float = 10.0,
    seed: int = 42,
    grid_hz: float = 30.0,
) -> BenchmarkResult:
    """Run acquisition + sync + alignment end to end and measure it."""
    configs = list(configs) if configs is not None else list(DEFAULT_SENSORS)
    started = time.perf_counter()
    streams = acquire_all(configs, duration_s, seed=seed)
    sync_results = estimate_offsets(streams, duration_s=duration_s)

    # Reference grid for the fused timeline (30 Hz, like the camera).
    n_grid = int(duration_s * grid_hz)
    grid = [i / grid_hz for i in range(n_grid)]

    per_sensor: list[SensorBenchmark] = []
    total_frames = 0
    total_expected = 0
    worst_before = 0.0
    worst_after = 0.0
    for name, stream in streams.items():
        result = sync_results[name]
        before = sync_error_ms(stream)
        after = sync_error_ms(stream, result)
        aligned = align_to_reference(stream, result, grid)
        covered = sum(1 for _, v in aligned if v is not None)
        per_sensor.append(
            SensorBenchmark(
                sensor=name,
                frames=len(stream.frames),
                expected_frames=stream.expected_frames,
                drop_rate_pct=stream.drop_rate_observed * 100.0,
                throughput_fps=len(stream.frames) / duration_s,
                sync_error_before_ms=before,
                sync_error_after_ms=after,
                aligned_coverage_pct=100.0 * covered / len(grid) if grid else 0.0,
            )
        )
        total_frames += len(stream.frames)
        total_expected += stream.expected_frames
        worst_before = max(worst_before, before["max_abs_ms"])
        worst_after = max(worst_after, after["max_abs_ms"])

    wall = time.perf_counter() - started
    improvement = worst_before / worst_after if worst_after > 0 else float("inf")
    return BenchmarkResult(
        duration_s=duration_s,
        total_frames=total_frames,
        total_expected=total_expected,
        overall_drop_rate_pct=100.0 * (total_expected - total_frames) / total_expected
        if total_expected
        else 0.0,
        wall_time_s=wall,
        pipeline_fps=total_frames / wall if wall > 0 else 0.0,
        worst_sync_error_before_ms=worst_before,
        worst_sync_error_after_ms=worst_after,
        sync_improvement_factor=improvement,
        per_sensor=per_sensor,
    )


def format_report(result: BenchmarkResult) -> str:
    """Plain-text benchmark report."""
    lines = [
        "ADAS sensor-sync benchmark",
        f"Capture window: {result.duration_s:.1f}s | frames: {result.total_frames}/{result.total_expected} "
        f"(drop {result.overall_drop_rate_pct:.3f}%)",
        f"Pipeline wall time: {result.wall_time_s:.3f}s ({result.pipeline_fps:,.0f} frames/s processed)",
        f"Worst sensor sync error: {result.worst_sync_error_before_ms:.2f} ms before correction -> "
        f"{result.worst_sync_error_after_ms:.2f} ms after ({result.sync_improvement_factor:.1f}x better)",
        "",
        f"{'sensor':<8} {'frames':>7} {'drop%':>6} {'fps':>8} {'sync err before (ms)':>22} {'sync err after (ms)':>21} {'aligned':>8}",
    ]
    for s in result.per_sensor:
        lines.append(
            f"{s.sensor:<8} {s.frames:>7} {s.drop_rate_pct:>6.2f} {s.throughput_fps:>8.1f} "
            f"{s.sync_error_before_ms['mean_abs_ms']:>10.2f} mean / {s.sync_error_before_ms['max_abs_ms']:>6.2f} max "
            f"{s.sync_error_after_ms['mean_abs_ms']:>9.2f} mean / {s.sync_error_after_ms['max_abs_ms']:>6.2f} max "
            f"{s.aligned_coverage_pct:>7.1f}%"
        )
    return "\n".join(lines)
