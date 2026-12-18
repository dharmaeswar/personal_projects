"""Generative-model arena: pairwise evaluation of image/video models.

Added Dec 18, 2026 for the OpenArt Software Engineer, GTM role: the
Arena surface where creators compare generative models, and the model
evaluation behind it (quality, capability, reliability, real-world use).

Deterministic and offline. Models are seeded profiles with per-category
quality scores; no image/video model is called. A battle samples two
models for one prompt category, scores each output on quality, prompt
adherence, latency and failure, and records a winner (or tie). Ratings
use Elo updates; reports give win rate, Elo, failure rate and mean
latency per model, plus a trend-to-prototype score that ranks emerging
capability categories by demand growth and current quality gap -- the
GTM signal for what to prototype next.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class GenModel:
    name: str
    modality: str  # "image" | "video"
    quality: Dict[str, float]  # category -> 0..1 expected quality
    latency_s: float
    failure_rate: float  # 0..1


@dataclass
class Battle:
    category: str
    model_a: str
    model_b: str
    winner: Optional[str]  # None = tie / both failed
    score_a: float
    score_b: float


@dataclass
class ModelReport:
    name: str
    battles: int
    wins: int
    win_rate: float
    elo: float
    failures: int
    failure_rate: float
    mean_latency_s: float


SEEDED_MODELS = [
    GenModel("img-alpha", "image",
             {"portrait": 0.82, "product": 0.78, "anime": 0.71}, 4.0, 0.02),
    GenModel("img-beta", "image",
             {"portrait": 0.76, "product": 0.84, "anime": 0.80}, 6.5, 0.04),
    GenModel("img-gamma", "image",
             {"portrait": 0.70, "product": 0.69, "anime": 0.88}, 3.0, 0.06),
    GenModel("vid-alpha", "video",
             {"portrait": 0.74, "product": 0.72, "anime": 0.66}, 38.0, 0.08),
    GenModel("vid-beta", "video",
             {"portrait": 0.80, "product": 0.77, "anime": 0.73}, 55.0, 0.05),
]


class Arena:
    """Pairwise battles with Elo ratings and reliability tracking."""

    def __init__(self, models: List[GenModel], seed: int = 7,
                 elo_k: float = 32.0, tie_margin: float = 0.03):
        if len(models) < 2:
            raise ValueError("arena needs at least two models")
        self.models = {m.name: m for m in models}
        self.rng = random.Random(seed)
        self.elo_k = elo_k
        self.tie_margin = tie_margin
        self.elo: Dict[str, float] = {m.name: 1500.0 for m in models}
        self.battles: List[Battle] = []
        self._wins: Dict[str, int] = {m.name: 0 for m in models}
        self._played: Dict[str, int] = {m.name: 0 for m in models}
        self._failures: Dict[str, int] = {m.name: 0 for m in models}
        self._latency: Dict[str, List[float]] = {m.name: [] for m in models}

    def _sample_score(self, model: GenModel, category: str) -> float:
        """Score one generation; -1.0 means the generation failed."""
        self._played[model.name] += 1
        latency = model.latency_s * self.rng.uniform(0.8, 1.25)
        self._latency[model.name].append(latency)
        if self.rng.random() < model.failure_rate:
            self._failures[model.name] += 1
            return -1.0
        base = model.quality.get(category, 0.6)
        quality = min(1.0, max(0.0, self.rng.gauss(base, 0.07)))
        adherence = min(1.0, max(0.0, self.rng.gauss(base, 0.09)))
        # Latency penalty is mild: creators forgive slow if quality wins.
        speed = 1.0 / (1.0 + math.log1p(latency) / 10.0)
        return 0.6 * quality + 0.3 * adherence + 0.1 * speed

    def battle(self, name_a: str, name_b: str, category: str) -> Battle:
        a, b = self.models[name_a], self.models[name_b]
        score_a = self._sample_score(a, category)
        score_b = self._sample_score(b, category)
        if score_a < 0 and score_b < 0:
            winner = None
        elif score_b < 0 or score_a - score_b > self.tie_margin:
            winner = name_a
        elif score_a < 0 or score_b - score_a > self.tie_margin:
            winner = name_b
        else:
            winner = None
        self._update_elo(name_a, name_b, winner)
        if winner:
            self._wins[winner] += 1
        result = Battle(category, name_a, name_b, winner, score_a, score_b)
        self.battles.append(result)
        return result

    def _update_elo(self, name_a: str, name_b: str,
                    winner: Optional[str]) -> None:
        expected_a = 1.0 / (1.0 + 10 ** ((self.elo[name_b] - self.elo[name_a]) / 400.0))
        actual_a = 0.5 if winner is None else (1.0 if winner == name_a else 0.0)
        delta = self.elo_k * (actual_a - expected_a)
        self.elo[name_a] += delta
        self.elo[name_b] -= delta

    def run_round_robin(self, categories: List[str],
                        rounds: int = 20) -> List[Battle]:
        names = sorted(self.models)
        out = []
        for _ in range(rounds):
            for i, name_a in enumerate(names):
                for name_b in names[i + 1:]:
                    # Only compare within a modality, like a real arena.
                    if self.models[name_a].modality != self.models[name_b].modality:
                        continue
                    for category in categories:
                        out.append(self.battle(name_a, name_b, category))
        return out

    def leaderboard(self) -> List[ModelReport]:
        reports = []
        for name in self.models:
            played = self._played[name]
            lat = self._latency[name]
            reports.append(ModelReport(
                name=name, battles=played, wins=self._wins[name],
                win_rate=self._wins[name] / played if played else 0.0,
                elo=round(self.elo[name], 1),
                failures=self._failures[name],
                failure_rate=self._failures[name] / played if played else 0.0,
                mean_latency_s=sum(lat) / len(lat) if lat else 0.0,
            ))
        return sorted(reports, key=lambda r: r.elo, reverse=True)

    def best_for_category(self, category: str,
                          modality: str) -> Optional[str]:
        """Highest seeded quality in a category, reliability-adjusted."""
        candidates = [m for m in self.models.values()
                      if m.modality == modality]
        if not candidates:
            return None
        return max(candidates,
                   key=lambda m: m.quality.get(category, 0.6)
                   * (1.0 - m.failure_rate)).name


def trend_to_prototype_score(demand_growth: float, quality_gap: float,
                             build_weeks: float) -> float:
    """Rank an emerging capability for prototyping (GTM signal).

    demand_growth: fractional growth in creator demand (e.g. 0.4 = +40%).
    quality_gap: 0..1 gap between best current output and what users want.
    build_weeks: rough prototype cost. Higher score = prototype sooner.
    """
    if build_weeks <= 0:
        raise ValueError("build_weeks must be positive")
    return round((demand_growth * 2.0 + quality_gap) / math.sqrt(build_weeks), 4)


def rank_prototypes(candidates: List[Dict]) -> List[Dict]:
    scored = [dict(c, score=trend_to_prototype_score(
        c["demand_growth"], c["quality_gap"], c["build_weeks"]))
        for c in candidates]
    return sorted(scored, key=lambda c: c["score"], reverse=True)


def demo() -> List[ModelReport]:
    arena = Arena(SEEDED_MODELS, seed=7)
    arena.run_round_robin(["portrait", "product", "anime"], rounds=20)
    return arena.leaderboard()


if __name__ == "__main__":
    for row in demo():
        print(f"{row.name:10s} elo={row.elo:7.1f} win_rate={row.win_rate:.3f} "
              f"battles={row.battles} failures={row.failures} "
              f"mean_latency={row.mean_latency_s:.1f}s")
    ranked = rank_prototypes([
        {"name": "character-consistency", "demand_growth": 0.45,
         "quality_gap": 0.35, "build_weeks": 3},
        {"name": "video-extend", "demand_growth": 0.30,
         "quality_gap": 0.25, "build_weeks": 2},
        {"name": "style-transfer", "demand_growth": 0.12,
         "quality_gap": 0.15, "build_weeks": 1},
    ])
    for item in ranked:
        print(f"prototype {item['name']}: score={item['score']}")
