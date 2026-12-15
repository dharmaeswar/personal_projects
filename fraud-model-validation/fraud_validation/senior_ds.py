"""Senior data-science model governance: registry, validation gates, review packet.

Synthetic, dependency-free helpers for leading model development with best
practices: every candidate model is registered with its data window and
owner, must pass data-quality / performance / stability gates before
promotion, and produces a plain-language review packet a stakeholder or a
junior scientist can audit.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ModelCard:
    name: str
    owner: str
    train_window: str
    auc: float
    calibration_error: float
    drift_psi: float
    data_quality_pass: bool
    features: list[str] = field(default_factory=list)


GATES = {
    "min_auc": 0.70,
    "max_calibration_error": 0.05,
    "max_drift_psi": 0.10,
}


def evaluate_gates(card: ModelCard, gates: dict | None = None) -> dict:
    """Return per-gate pass/fail plus an overall promotion decision."""
    g = {**GATES, **(gates or {})}
    checks = {
        "data_quality": card.data_quality_pass,
        "auc": card.auc >= g["min_auc"],
        "calibration": card.calibration_error <= g["max_calibration_error"],
        "drift": card.drift_psi <= g["max_drift_psi"],
    }
    return {"checks": checks, "promote": all(checks.values()),
            "failed": [k for k, ok in checks.items() if not ok]}


def champion_challenger(champion: ModelCard, challenger: ModelCard,
                        min_auc_gain: float = 0.005) -> dict:
    """Promote challenger only if it passes gates and beats champion AUC."""
    verdict = evaluate_gates(challenger)
    gain = round(challenger.auc - champion.auc, 4)
    promote = verdict["promote"] and gain >= min_auc_gain
    return {"promote_challenger": promote, "auc_gain": gain,
            "challenger_failed_gates": verdict["failed"]}


def review_packet(card: ModelCard) -> list[str]:
    """Plain-language lines for stakeholder / peer review of a model."""
    verdict = evaluate_gates(card)
    lines = [
        f"Model {card.name} (owner {card.owner}, trained {card.train_window}).",
        f"AUC {card.auc:.3f}, calibration error {card.calibration_error:.3f}, "
        f"drift PSI {card.drift_psi:.3f}, features: {', '.join(card.features) or 'none listed'}.",
    ]
    if verdict["promote"]:
        lines.append("All validation gates pass; ready for stakeholder review.")
    else:
        lines.append("Blocked gates: " + ", ".join(verdict["failed"]) +
                     ". Fix before promotion; do not ship on AUC alone.")
    return lines


def sample_cards() -> tuple[ModelCard, ModelCard]:
    champion = ModelCard("payments-risk-v1", "ds-team", "2026-09", 0.764, 0.031, 0.04,
                         True, ["amount", "channel", "velocity_1h"])
    challenger = ModelCard("payments-risk-v2", "ds-team", "2026-11", 0.781, 0.027, 0.06,
                           True, ["amount", "channel", "velocity_1h", "device_age"])
    return champion, challenger


if __name__ == "__main__":
    champ, chall = sample_cards()
    for line in review_packet(chall):
        print(line)
    print(champion_challenger(champ, chall))
