"""End-to-end run: train a base model on short-horizon data, fine-tune it on
long-horizon episodes, evaluate before/after on a held-out set, apply the
regression gate, and estimate the error rate from a sampled oversight review.

Usage: python run_finetune.py [--seed N] [--out-dir DIR]
Writes finetuning_report.json and finetuning_report.txt into the out dir
(default: this project folder).
"""

import argparse
import json
import os

import numpy as np

from finetune import (
    evaluate,
    finetune,
    generate_episodes,
    mcnemar_exact,
    oversight_report,
    regression_gate,
    split_by_episode,
    train_base,
)

HERE = os.path.dirname(os.path.abspath(__file__))


def run(seed=0, out_dir=None):
    out_dir = out_dir or HERE
    os.makedirs(out_dir, exist_ok=True)
    ckpt_dir = os.path.join(out_dir, "checkpoints")
    os.makedirs(ckpt_dir, exist_ok=True)

    # 1. Base task: short-horizon data where the early-decision signal is noise.
    Xb, yb, eb, sb = generate_episodes(400, seed=seed, task="base")
    base_split = split_by_episode(Xb, yb, eb, sb, seed=seed)
    base_model, base_hist = train_base(
        *base_split["train"][:2], *base_split["val"][:2], seed=seed
    )

    # 2. Target task: long-horizon episodes where early decisions matter late.
    Xt, yt, et, st = generate_episodes(500, seed=seed + 1, task="target")
    tgt = split_by_episode(Xt, yt, et, st, seed=seed + 1)
    tuned_model, tune_hist = finetune(
        base_model,
        *tgt["train"][:2],
        *tgt["val"][:2],
        checkpoint_dir=ckpt_dir,
    )
    tuned_model.save_checkpoint(os.path.join(ckpt_dir, "best.json"))

    # 3. Evaluate before/after on the held-out target test set.
    X_test, y_test, _, step_test = tgt["test"]
    base_eval = evaluate(base_model, X_test, y_test, step_test, seed=seed)
    tuned_eval = evaluate(tuned_model, X_test, y_test, step_test, seed=seed)
    p_value = mcnemar_exact(
        y_test, base_model.predict(X_test), tuned_model.predict(X_test)
    )
    gate = regression_gate(base_eval, tuned_eval)
    oversight = oversight_report(y_test, tuned_model.predict(X_test), seed=seed)

    report = {
        "seed": seed,
        "base_train_epochs": len(base_hist),
        "base_final_train_loss": base_hist[-1]["train_loss"],
        "finetune_epochs": len(tune_hist),
        "finetune_final_train_loss": tune_hist[-1]["train_loss"],
        "base": base_eval,
        "finetuned": tuned_eval,
        "mcnemar_p_value": p_value,
        "gate": gate,
        "oversight": oversight,
    }
    with open(os.path.join(out_dir, "finetuning_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    lines = [
        "Finetuning Evaluation Harness — report",
        f"Seed: {seed}",
        "",
        f"Base model (trained on short-horizon data): "
        f"held-out accuracy {base_eval['accuracy']:.3f} "
        f"95% CI [{base_eval['ci_95'][0]:.3f}, {base_eval['ci_95'][1]:.3f}] "
        f"(n={base_eval['n']})",
        f"  short-horizon accuracy: {base_eval['slices']['short']:.3f}",
        f"  long-horizon accuracy:  {base_eval['slices']['long']:.3f}",
        f"Fine-tuned model: held-out accuracy {tuned_eval['accuracy']:.3f} "
        f"95% CI [{tuned_eval['ci_95'][0]:.3f}, {tuned_eval['ci_95'][1]:.3f}]",
        f"  short-horizon accuracy: {tuned_eval['slices']['short']:.3f}",
        f"  long-horizon accuracy:  {tuned_eval['slices']['long']:.3f}",
        f"Overall gain: {gate['overall_gain']:+.3f} "
        f"(McNemar p = {p_value:.4f})",
        f"Regression gate: {gate['decision']}"
        + ("" if gate["decision"] == "SHIP" else f" — {'; '.join(gate['reasons'])}"),
        "",
        f"Oversight: reviewed {oversight['reviewed']} of {oversight['total']} steps "
        f"({oversight['review_rate']:.0%} sample); sampled error rate "
        f"{oversight['sampled_error_rate']:.3f} "
        f"95% CI [{oversight['error_rate_ci_95'][0]:.3f}, "
        f"{oversight['error_rate_ci_95'][1]:.3f}]; true error rate "
        f"{oversight['true_error_rate']:.3f}; "
        f"review burden saved {oversight['review_burden_saved']:.0%}.",
    ]
    with open(os.path.join(out_dir, "finetuning_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    run(seed=args.seed, out_dir=args.out_dir)
