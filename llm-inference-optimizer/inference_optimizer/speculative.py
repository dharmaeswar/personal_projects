"""Speculative decoding simulator.

In production inference, the big target model is the bottleneck: one
forward pass per token. Speculative decoding lets a small, cheap draft
model propose several tokens, then the target model verifies them all in
a single forward pass. Every proposed token the target accepts is a free
token; the first rejection stops the run, and the target still emits one
bonus token from its own distribution, so a step always makes progress.

The simulator is deterministic and seeded: given a per-token acceptance
probability it draws the accept/reject outcome for each proposed token
from a seeded RNG, so a benchmark run is reproducible. It reports the
tokens produced, the number of target forward passes, the measured
acceptance rate, and the speedup against the non-speculative baseline
(one token per target pass). The closed-form expectation for the tokens
per target pass is (1 - p**(k+1)) / (1 - p) for lookahead k and
acceptance probability p; the simulation is checked against it in the
tests. This is a scheduling model, not a measurement of real hardware.
"""

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class SpeculativeConfig:
    """One speculative-decoding configuration."""

    draft_lookahead: int
    accept_prob: float

    def __post_init__(self):
        if self.draft_lookahead < 1:
            raise ValueError("draft_lookahead must be at least 1")
        if not 0.0 <= self.accept_prob <= 1.0:
            raise ValueError("accept_prob must be between 0 and 1")


@dataclass
class SpeculativeResult:
    """Outcome of one speculative-decoding simulation."""

    config: SpeculativeConfig
    target_tokens: int
    target_passes: int
    proposed_tokens: int
    accepted_tokens: int
    seed: int

    @property
    def acceptance_rate(self) -> float:
        """Fraction of proposed tokens the target accepted."""
        if self.proposed_tokens == 0:
            return 0.0
        return self.accepted_tokens / self.proposed_tokens

    @property
    def tokens_per_target_pass(self) -> float:
        """Tokens produced per expensive target forward pass."""
        if self.target_passes == 0:
            return 0.0
        return self.target_tokens / self.target_passes

    @property
    def speedup_vs_baseline(self) -> float:
        """Speedup over non-speculative decoding (1 token per pass)."""
        return self.tokens_per_target_pass


def expected_tokens_per_pass(draft_lookahead: int, accept_prob: float) -> float:
    """Closed-form expected tokens per target pass.

    With lookahead k and per-token acceptance probability p, a step
    yields 1 + p + p**2 + ... + p**k accepted-or-bonus tokens in
    expectation: the geometric sum (1 - p**(k+1)) / (1 - p). At p = 1
    every proposal is accepted, so a step yields k + 1 tokens.
    """
    if not 0.0 <= accept_prob <= 1.0:
        raise ValueError("accept_prob must be between 0 and 1")
    if draft_lookahead < 1:
        raise ValueError("draft_lookahead must be at least 1")
    if accept_prob == 1.0:
        return float(draft_lookahead + 1)
    return (1.0 - accept_prob ** (draft_lookahead + 1)) / (1.0 - accept_prob)


def simulate_speculative(target_tokens: int, config: SpeculativeConfig,
                         seed: int = 0) -> SpeculativeResult:
    """Simulate speculative decoding until ``target_tokens`` are produced.

    Each step the draft proposes up to ``draft_lookahead`` tokens. Each
    proposal is accepted with probability ``accept_prob`` (seeded draw);
    the first rejection ends the run of accepted tokens, and the target
    then emits one bonus token, so a step always produces at least one
    token. A step costs exactly one target forward pass.
    """
    if target_tokens <= 0:
        raise ValueError("target_tokens must be positive")
    rng = random.Random(seed)
    produced = 0
    passes = 0
    proposed = 0
    accepted = 0
    while produced < target_tokens:
        step_tokens = 0
        for _ in range(config.draft_lookahead):
            if produced + step_tokens >= target_tokens:
                break
            proposed += 1
            if rng.random() < config.accept_prob:
                accepted += 1
                step_tokens += 1
            else:
                break
        # Bonus token from the target's own distribution.
        step_tokens += 1
        produced += step_tokens
        passes += 1
    return SpeculativeResult(
        config=config,
        target_tokens=produced,
        target_passes=passes,
        proposed_tokens=proposed,
        accepted_tokens=accepted,
        seed=seed,
    )


def compare_lookaheads(target_tokens: int, accept_prob: float,
                       lookaheads, seed: int = 0):
    """Run the same workload at several lookaheads; rank by speedup.

    Returns a list of ``SpeculativeResult`` sorted by tokens per target
    pass, best first. A larger lookahead only helps while the draft
    keeps being accepted — past the point where rejections dominate,
    extra proposals are wasted draft work.
    """
    results = [
        simulate_speculative(
            target_tokens,
            SpeculativeConfig(draft_lookahead=k, accept_prob=accept_prob),
            seed=seed,
        )
        for k in lookaheads
    ]
    return sorted(results, key=lambda r: r.tokens_per_target_pass,
                  reverse=True)


def acceptance_gate(result: SpeculativeResult, min_speedup: float) -> bool:
    """Pass/fail gate: does this config beat the baseline by enough?

    A speculative setup ships only when its measured speedup clears the
    threshold — a draft that is barely accepted costs draft compute for
    no gain. Returns True when the config passes.
    """
    if min_speedup < 1.0:
        raise ValueError("min_speedup must be at least 1.0")
    return result.speedup_vs_baseline >= min_speedup
