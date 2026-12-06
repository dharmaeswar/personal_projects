"""Run the ML lifecycle demo: feature pipeline, champion vs neural-network
training, experiment tracking with a promotion gate, scoring latency, and
a drift-triggered retraining check. Writes ml_lifecycle_report.txt and
experiments.json next to this script."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fraud_validation.data import FEATURES, generate_transactions, train_test_split
from fraud_validation.ml_lifecycle import (
    ExperimentRegistry,
    NeuralNetModel,
    build_features,
    build_ml_lifecycle_section,
    evaluate_candidate,
    measure_scoring_latency,
    retraining_signal,
)
from fraud_validation.models import ChampionModel


def main() -> None:
    here = Path(__file__).resolve().parent
    raw = generate_transactions()
    featured = build_features(raw)
    train, test = train_test_split(featured)

    champion_eval = evaluate_candidate(ChampionModel(), train, test)
    neural_model = NeuralNetModel()
    neural_eval = evaluate_candidate(neural_model, train, test)

    registry = ExperimentRegistry(here / "experiments.json")
    champion_run = registry.log_run(
        "fraud-scorer",
        {"model": "logistic_regression"},
        champion_eval,
    )
    registry.promote(champion_run["run_id"])
    neural_run = registry.log_run(
        "fraud-scorer",
        {"model": "mlp", "hidden_layer_sizes": (16,), "activation": "relu"},
        neural_eval,
    )
    promotion = registry.promote(neural_run["run_id"])

    latency = measure_scoring_latency(neural_model, test)
    retraining = retraining_signal(train, test, columns=FEATURES)

    section = build_ml_lifecycle_section(
        champion_eval, neural_eval, registry, promotion, latency, retraining
    )
    report_path = here / "ml_lifecycle_report.txt"
    report_path.write_text(
        "FRAUD-SCORING ML LIFECYCLE (Adobe Risk Platform demo)\n"
        f"Transactions: {len(featured)} synthetic, seeded\n"
        + section
    )
    print(report_path.read_text())
    print(f"Registry: {here / 'experiments.json'} ({len(registry.runs)} runs)")


if __name__ == "__main__":
    main()
