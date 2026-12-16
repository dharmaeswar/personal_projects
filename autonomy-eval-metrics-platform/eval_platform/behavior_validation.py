"""Behavior-validation evidence for a driving release (synthetic, Dec 16 2026).

Turns scenario-catalog results + fleet/sim exposure into a go/no-go
recommendation: ODD coverage vs target, pass criteria per scenario,
event-rate Wilson confidence bound, and exposure still needed to bound
a rare-event rate (rule-of-three / Poisson upper bound). No real vehicle,
fleet, or simulator data; inputs are caller-supplied counts.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field

Z95 = 1.959963984540054

def wilson_upper(events: int, trials: int, z: float = Z95) -> float:
    """Upper Wilson score bound for a binomial rate."""
    if trials <= 0: raise ValueError("trials must be > 0")
    if not 0 <= events <= trials: raise ValueError("events out of range")
    p = events / trials; d = 1 + z*z/trials
    centre = (p + z*z/(2*trials)) / d
    half = z * math.sqrt(p*(1-p)/trials + z*z/(4*trials*trials)) / d
    return min(1.0, centre + half)

def exposure_needed(target_rate: float, confidence: float = 0.95) -> float:
    """Exposure (miles/runs) with zero events to bound rate <= target.

    Poisson: P(0 events)=exp(-rate*exposure); solve for exposure.
    At 95% this is ~3/target (rule of three)."""
    if target_rate <= 0: raise ValueError("target_rate must be > 0")
    if not 0 < confidence < 1: raise ValueError("confidence in (0,1)")
    return -math.log(1 - confidence) / target_rate

@dataclass
class ScenarioResult:
    name: str; odd_cell: str; runs: int; failures: int
    max_failure_rate: float  # measurable pass criterion
    @property
    def passed(self) -> bool:
        return self.runs > 0 and wilson_upper(self.failures, self.runs) <= self.max_failure_rate

@dataclass
class ReleaseEvidence:
    scenarios: list[ScenarioResult]
    odd_cells_target: set[str]
    exposure: float            # miles or sim-hours accumulated
    safety_events: int
    target_event_rate: float   # per unit exposure
    coverage_target: float = 0.95
    def coverage(self) -> float:
        covered = {s.odd_cell for s in self.scenarios if s.runs > 0}
        return len(covered & self.odd_cells_target) / max(1, len(self.odd_cells_target))
    def event_rate_upper(self) -> float:
        # Poisson upper bound approx via Wilson on exposure units is wrong;
        # use chi-square-free bound: (events + z^2/2 + z*sqrt(events+z^2/4))/exposure
        if self.exposure <= 0: raise ValueError("exposure must be > 0")
        e, z = self.safety_events, Z95
        return (e + z*z/2 + z*math.sqrt(e + z*z/4)) / self.exposure
    def recommendation(self) -> dict:
        reasons = []
        if self.coverage() < self.coverage_target:
            reasons.append(f"ODD coverage {self.coverage():.1%} < target {self.coverage_target:.0%}")
        failed = [s.name for s in self.scenarios if not s.passed]
        if failed: reasons.append(f"scenario pass criteria unmet: {', '.join(failed)}")
        if self.event_rate_upper() > self.target_event_rate:
            need = exposure_needed(self.target_event_rate)
            reasons.append(f"event-rate upper bound {self.event_rate_upper():.2e} > target "
                           f"{self.target_event_rate:.2e}; ~{need:,.0f} zero-event exposure needed")
        return {"go": not reasons, "coverage": self.coverage(),
                "event_rate_upper": self.event_rate_upper(), "reasons": reasons}
