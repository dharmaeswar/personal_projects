"""End-to-end demo: acquire five ADAS sensors, sync them, benchmark it."""

from sensor_sync.acquisition import DEFAULT_SENSORS, acquire_all
from sensor_sync.benchmark import benchmark, format_report
from sensor_sync.sync import estimate_offsets, sync_error_ms

DURATION_S = 10.0


def main() -> None:
    streams = acquire_all(DEFAULT_SENSORS, DURATION_S)
    print("Acquired streams (10 s capture):")
    for name, stream in streams.items():
        print(
            f"  {name:<8} {len(stream.frames):>5}/{stream.expected_frames} frames "
            f"(dropped {stream.dropped}, {stream.drop_rate_observed * 100:.2f}%)"
        )
    print()
    results = estimate_offsets(streams, duration_s=DURATION_S)
    print("Estimated clock errors (from shared sync pulses):")
    for name, r in results.items():
        cfg = streams[name].config
        print(
            f"  {name:<8} offset {r.offset_ms:>7.2f} ms (true {cfg.offset_ms:>6.1f}) | "
            f"drift {r.drift_ppm:>6.1f} ppm (true {cfg.drift_ppm:>5.0f}) | "
            f"residual mean |err| {r.residual_mean_abs_ms:.2f} ms, max {r.residual_max_abs_ms:.2f} ms"
        )
    print()
    worst_before = max(sync_error_ms(s)["max_abs_ms"] for s in streams.values())
    worst_after = max(
        sync_error_ms(s, results[n])["max_abs_ms"] for n, s in streams.items()
    )
    print(
        f"Worst sync error across sensors: {worst_before:.2f} ms before correction "
        f"-> {worst_after:.2f} ms after ({worst_before / worst_after:.1f}x better)"
    )
    print()
    print(format_report(benchmark(duration_s=DURATION_S)))


if __name__ == "__main__":
    main()
