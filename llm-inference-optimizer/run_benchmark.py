"""Reproducible serving benchmark: baseline vs INT8 vs speculative decoding.

Runs one fixed workload (a model preset on a hardware preset, a fixed
token count, a fixed seed) through four serving configs and prints a
table the same way every run, so an optimisation is only claimed when
the numbers move:

- baseline: FP16 weights, one token per target forward pass.
- int8: INT8 weights (halved weight traffic) via the roofline profiler.
- speculative: FP16 weights with speculative decoding (draft lookahead 4,
  acceptance 0.80), which multiplies the tokens per target pass.
- speculative+int8: both together — the config an inference team ships
  when the accuracy gate for INT8 passes and the draft is well accepted.

All numbers are model outputs from seeded, synthetic inputs — not
measurements of real hardware. Run: ``python run_benchmark.py``.
"""

from inference_optimizer.model import PRESETS
from inference_optimizer.profiler import HARDWARE_PRESETS, profile
from inference_optimizer.speculative import (
    SpeculativeConfig,
    simulate_speculative,
)

MODEL_NAME = "small-2b"
HARDWARE_NAME = "accel-80gb"
BATCH = 16
SEQ_LEN = 2048
TARGET_TOKENS = 512
DRAFT_LOOKAHEAD = 4
ACCEPT_PROB = 0.80
SEED = 7


def benchmark():
    """Run the four configs; return a list of (config, tokens/sec) rows."""
    model = PRESETS[MODEL_NAME]
    hardware = HARDWARE_PRESETS[HARDWARE_NAME]

    base = profile(model, hardware, BATCH, SEQ_LEN, dtype_bytes=2)
    int8 = profile(model, hardware, BATCH, SEQ_LEN, dtype_bytes=1)
    spec = simulate_speculative(
        TARGET_TOKENS,
        SpeculativeConfig(draft_lookahead=DRAFT_LOOKAHEAD,
                          accept_prob=ACCEPT_PROB),
        seed=SEED,
    )
    rows = [
        ("baseline fp16", base["throughput_tokens_per_sec"]),
        ("int8", int8["throughput_tokens_per_sec"]),
        ("speculative k=4 p=0.80",
         base["throughput_tokens_per_sec"] * spec.tokens_per_target_pass),
        ("speculative+int8",
         int8["throughput_tokens_per_sec"] * spec.tokens_per_target_pass),
    ]
    return rows, spec


def main():
    rows, spec = benchmark()
    best_name, best_tps = max(rows, key=lambda r: r[1])
    print(f"model={MODEL_NAME} hardware={HARDWARE_NAME} batch={BATCH} "
          f"seq_len={SEQ_LEN} seed={SEED}")
    print(f"speculative: accepted {spec.accepted_tokens}/"
          f"{spec.proposed_tokens} proposals "
          f"({spec.acceptance_rate:.3f}), {spec.tokens_per_target_pass:.2f} "
          f"tokens/target pass over {spec.target_passes} passes")
    print(f"{'config':<24} {'tokens/sec':>12} {'vs baseline':>12}")
    baseline_tps = rows[0][1]
    for name, tps in rows:
        print(f"{name:<24} {tps:>12.1f} {tps / baseline_tps:>11.2f}x")
    print(f"best: {best_name} at {best_tps:.1f} tokens/sec")


if __name__ == "__main__":
    main()
