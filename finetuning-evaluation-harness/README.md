# Finetuning Evaluation Harness

Fine-tune a model on long-horizon tasks and evaluate it before and after,
with statistical rigor and a regression gate — the loop a research team runs
when a model's early decisions have consequences much later.

## The problem

A model trained only on short-horizon data never learns that an early decision
matters: in the synthetic task here, each episode is an 8-step decision
sequence where the correct action depends on an immediate cue **and** on an
early-decision signal whose influence grows with the step index. A base model
trained on short-horizon data (where that signal is noise) scores well on
early steps and poorly on late ones. Fine-tuning on long-horizon episodes
teaches it the signal — and the harness proves the improvement is real before
the checkpoint ships.

## What it does

- **Data** (`finetune/data.py`): seeded synthetic episodes for a `base`
  (short-horizon) task and a `target` (long-horizon) task; splits are by
  episode id, so no episode leaks across train/val/test.
- **Model** (`finetune/model.py`): a small NumPy logistic-regression model
  with JSON checkpoints — the harness is about the fine-tuning loop, so the
  model stays small, inspectable, and reproducible.
- **Training** (`finetune/training.py`): base training, then fine-tuning at a
  lower learning rate with early stopping on validation loss; the best
  checkpoint is restored and the base model is never modified.
- **Evaluation** (`finetune/evaluate.py`): held-out accuracy overall and
  per horizon slice (short vs long), bootstrap 95% confidence intervals, and
  an exact McNemar test on paired before/after predictions.
- **Gate** (`finetune/gates.py`): a checkpoint ships only if overall accuracy
  improves by at least 2 points and no horizon slice regresses by more than
  1 point.
- **Oversight** (`finetune/oversight.py`): review a 20% sample of steps
  instead of every step; a Wilson interval estimates the true error rate and
  the report states how much review work was saved.

## Results (seed 0, `python run_finetune.py`)

| Model | Held-out accuracy | 95% CI | Short-horizon | Long-horizon |
| --- | --- | --- | --- | --- |
| Base (short-horizon training) | 0.799 | [0.771, 0.826] | 0.848 | 0.750 |
| Fine-tuned | 0.925 | [0.905, 0.943] | 0.853 | 0.998 |

Overall gain +0.126 (McNemar p < 0.0001). Regression gate: **SHIP** — no slice
regressed. Oversight: 160 of 800 steps reviewed (20% sample); sampled error
rate 0.113, 95% CI [0.072, 0.171], true error rate 0.075; review burden saved
80%. Full numbers in `finetuning_report.json` / `finetuning_report.txt`;
the winning checkpoint is `checkpoints/best.json`.

## Imbalanced (fraud-like) evaluation (new, Dec 2026)

A fine-tuned model is only useful if it still wins where fraud lives: a
2%-positive stream where accuracy is meaningless and the operating
threshold decides review volume and missed fraud. `finetune/imbalanced.py`
scores the base and fine-tuned models on the same seeded 5,000-case stream
(106 positives, 2.1%) and compares them with precision/recall/F1 at an
operating threshold, fraud capture by score decile, and a cost-tuned
threshold (false-positive review $25, missed fraud $500).

Results (seed 0, `python run_imbalanced_eval.py`): at threshold 0.50 the
fine-tuned model catches 92.4% of fraud (recall +0.245 vs base) at
precision 0.301 (F1 0.454 vs 0.346), flagging 326 cases vs 310. The
cost-tuned threshold is 0.55 for the fine-tuned model ($7,850 total cost)
vs 0.50 for the base ($22,950). The top score decile holds 92.5% of all
fraud. Full numbers in `imbalanced_eval_report.json` /
`imbalanced_eval_report.txt`.

## Run it

```bash
pip install -r requirements.txt
python run_finetune.py            # full pipeline, writes the reports
python run_imbalanced_eval.py     # imbalanced before/after evaluation
python -m pytest -q               # 34 tests
```

## Honesty limits

- The task, the data, and the model are synthetic; the models are small
  logistic-regression stand-ins, not LLMs, and no real model was fine-tuned
  here. The project demonstrates the fine-tuning and evaluation methodology:
  checkpoint selection, slice analysis, paired significance testing,
  regression gates, and sampled oversight.
- The imbalanced scores are synthetic too: seeded Gaussian score streams,
  not real transactions or fraud labels. They demonstrate operating-point
  analysis, decile capture, and cost-based threshold tuning, not a claim
  about any real fraud rate or model.
- The 0.998 long-horizon accuracy is a property of this clean synthetic task
  (the early-decision signal is exactly the missing feature); on a real task
  the gain would be smaller and noisier, which is why the harness reports
  confidence intervals and gates on them.
- No Anthropic system or data is used or evaluated here.
