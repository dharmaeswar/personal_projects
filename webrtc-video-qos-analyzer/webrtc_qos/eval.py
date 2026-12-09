"""Automated streaming-protocol evaluation framework.

Models the duty in Uber's Streaming Platform JD: "develop an automated
evaluation framework to assess streaming protocols and platforms against
application requirements and operational needs."

Each protocol profile carries *typical reference values* for latency,
jitter and loss resilience — textbook / vendor-documented ballparks, not
measurements of a real system. The framework scores a protocol against
an application's stated requirements (latency ceiling, loss it must
survive, jitter ceiling, variable-network operation, scale, interactivity)
and returns a per-criterion pass/fail list, a weighted score and a verdict
(FIT / MARGINAL / NOT FIT), plus a JSON + CSV report.

Protocols covered: WebRTC (UDP/SRTP), MoQ (QUIC), HLS and DASH (HTTP/TCP).
All inputs are seeded and deterministic; nothing here talks to a real
media server, measures real traffic, or claims production streaming
experience.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

# Typical reference values (ms / fractions), documented ballparks only.
PROTOCOL_PROFILES: dict[str, dict] = {
    "webrtc": {
        "transport": "UDP (SRTP over DTLS, ICE/STUN/TURN)",
        "typical_latency_ms": 150.0,
        "typical_jitter_ms": 15.0,
        "loss_resilience": 0.05,  # survives ~5% loss with FEC / NACK
        "variable_network_ok": True,
        "max_scale": 10_000,
        "interactive_ok": True,
    },
    "moq": {
        "transport": "QUIC (Media over QUIC)",
        "typical_latency_ms": 300.0,
        "typical_jitter_ms": 20.0,
        "loss_resilience": 0.05,
        "variable_network_ok": True,
        "max_scale": 100_000,
        "interactive_ok": True,
    },
    "hls": {
        "transport": "HTTP over TCP (segmented)",
        "typical_latency_ms": 6_000.0,
        "typical_jitter_ms": 100.0,
        "loss_resilience": 0.20,  # TCP retransmits hide loss; latency pays
        "variable_network_ok": True,
        "max_scale": 1_000_000,
        "interactive_ok": False,
    },
    "dash": {
        "transport": "HTTP over TCP (segmented)",
        "typical_latency_ms": 5_000.0,
        "typical_jitter_ms": 100.0,
        "loss_resilience": 0.20,
        "variable_network_ok": True,
        "max_scale": 1_000_000,
        "interactive_ok": False,
    },
}

# (criterion, weight) — latency and variable-network resilience matter most
# for real-time use cases such as AV telemetry and multimedia AI agents.
CRITERIA: list[tuple[str, float]] = [
    ("latency", 0.30),
    ("loss_resilience", 0.20),
    ("jitter", 0.15),
    ("variable_network", 0.15),
    ("scale", 0.10),
    ("interactivity", 0.10),
]


@dataclass(frozen=True)
class ApplicationRequirements:
    """What one application needs from a streaming protocol."""

    name: str
    max_latency_ms: float
    survive_loss_fraction: float  # worst loss the stream must survive
    max_jitter_ms: float
    variable_network: bool  # clients on unpredictable networks
    min_scale: int  # concurrent viewers / sessions
    interactive: bool  # two-way, sub-second interaction required


@dataclass
class CriterionResult:
    criterion: str
    passed: bool
    detail: str


@dataclass
class Evaluation:
    protocol: str
    requirements: str
    score: float  # weighted pass fraction, 0.0–1.0
    verdict: str  # FIT / MARGINAL / NOT FIT
    checks: list[CriterionResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "protocol": self.protocol,
            "requirements": self.requirements,
            "score": round(self.score, 3),
            "verdict": self.verdict,
            "checks": [
                {
                    "criterion": c.criterion,
                    "pass": c.passed,
                    "detail": c.detail,
                }
                for c in self.checks
            ],
        }


def evaluate(protocol: str, requirements: ApplicationRequirements) -> Evaluation:
    """Score one protocol against one set of requirements."""
    key = protocol.lower()
    if key not in PROTOCOL_PROFILES:
        raise ValueError(
            f"unknown protocol {protocol!r}; known: {sorted(PROTOCOL_PROFILES)}"
        )
    profile = PROTOCOL_PROFILES[key]
    checks: list[CriterionResult] = [
        CriterionResult(
            "latency",
            profile["typical_latency_ms"] <= requirements.max_latency_ms,
            f"typical {profile['typical_latency_ms']:.0f} ms vs "
            f"max {requirements.max_latency_ms:.0f} ms",
        ),
        CriterionResult(
            "loss_resilience",
            profile["loss_resilience"] >= requirements.survive_loss_fraction,
            f"survives {profile['loss_resilience']:.0%} loss vs "
            f"must survive {requirements.survive_loss_fraction:.0%}",
        ),
        CriterionResult(
            "jitter",
            profile["typical_jitter_ms"] <= requirements.max_jitter_ms,
            f"typical {profile['typical_jitter_ms']:.0f} ms vs "
            f"max {requirements.max_jitter_ms:.0f} ms",
        ),
        CriterionResult(
            "variable_network",
            (not requirements.variable_network)
            or profile["variable_network_ok"],
            "variable-network operation required"
            if requirements.variable_network
            else "variable-network operation not required",
        ),
        CriterionResult(
            "scale",
            profile["max_scale"] >= requirements.min_scale,
            f"scales to {profile['max_scale']:,} vs "
            f"needs {requirements.min_scale:,}",
        ),
        CriterionResult(
            "interactivity",
            (not requirements.interactive) or profile["interactive_ok"],
            "interactive" if requirements.interactive else "one-way is fine",
        ),
    ]
    weights = dict(CRITERIA)
    score = sum(weights[c.criterion] for c in checks if c.passed)
    if score >= 0.999:
        verdict = "FIT"
    elif score >= 0.70:
        verdict = "MARGINAL"
    else:
        verdict = "NOT FIT"
    return Evaluation(
        protocol=key,
        requirements=requirements.name,
        score=score,
        verdict=verdict,
        checks=checks,
    )


def evaluate_all(requirements: ApplicationRequirements) -> list[Evaluation]:
    """Rank every known protocol against the requirements.

    Best score first; ties break on lower typical latency.
    """
    ranked = [evaluate(name, requirements) for name in PROTOCOL_PROFILES]
    ranked.sort(
        key=lambda e: (
            -e.score,
            PROTOCOL_PROFILES[e.protocol]["typical_latency_ms"],
        )
    )
    return ranked


def write_evaluation(
    evaluations: list[Evaluation], out_dir: Path, run_name: str
) -> dict:
    """Write evaluation.json and evaluation.csv; return the summary dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "run": run_name,
        "requirements": evaluations[0].requirements if evaluations else None,
        "results": [e.to_dict() for e in evaluations],
    }
    (out_dir / "evaluation.json").write_text(json.dumps(summary, indent=2))
    with open(out_dir / "evaluation.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["protocol", "criterion", "pass", "detail"])
        for e in evaluations:
            for c in e.checks:
                writer.writerow([e.protocol, c.criterion, c.passed, c.detail])
            writer.writerow([e.protocol, "score", e.score, e.verdict])
    return summary


# Requirement sets used by the demo run and the tests.
AV_TELEMETRY_REQUIREMENTS = ApplicationRequirements(
    name="av-telemetry",
    max_latency_ms=500.0,
    survive_loss_fraction=0.05,
    max_jitter_ms=30.0,
    variable_network=True,
    min_scale=1_000,
    interactive=True,
)

LIVE_EVENT_REQUIREMENTS = ApplicationRequirements(
    name="live-event-broadcast",
    max_latency_ms=10_000.0,
    survive_loss_fraction=0.10,
    max_jitter_ms=200.0,
    variable_network=True,
    min_scale=500_000,
    interactive=False,
)
