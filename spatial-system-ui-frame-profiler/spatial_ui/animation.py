"""Physics-based animation and gesture input for spatial system UI.

System UI on visionOS moves panels with spring physics (the Core
Animation style: a panel glides in, overshoots slightly, and settles)
and takes input from eyes, hands, and voice. This module models both
sides with deterministic, testable code:

- ``SpringConfig`` / ``spring_progress`` — damped-harmonic-oscillator
  step response, the same maths a spring animation uses: underdamped
  springs overshoot and ring, critically damped springs settle fastest
  without overshoot, overdamped springs creep to rest.
- ``settle_time`` — how long a spring takes to come to rest inside a
  tolerance, sampled at the 90 Hz render rate.
- ``ease_in_out_cubic`` — a plain easing curve for fades and small moves.
- ``GestureStateMachine`` — the input state machine for a panel: gaze
  hovers it, a hand pinch confirms it, a voice command can also confirm
  it; illegal transitions are rejected instead of silently accepted.
"""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class SpringConfig:
    """One spring animation: stiffness, damping ratio, mass."""

    stiffness: float = 180.0   # N/m — higher is snappier
    damping_ratio: float = 0.7  # <1 underdamped, 1 critical, >1 overdamped
    mass: float = 1.0          # kg

    def __post_init__(self):
        if self.stiffness <= 0:
            raise ValueError("stiffness must be positive")
        if self.damping_ratio <= 0:
            raise ValueError("damping_ratio must be positive")
        if self.mass <= 0:
            raise ValueError("mass must be positive")

    @property
    def omega(self):
        """Undamped angular frequency (rad/s)."""
        return math.sqrt(self.stiffness / self.mass)


def spring_progress(t, config):
    """Spring position at time ``t`` seconds, from 0 (start) to 1 (rest).

    The exact step response of a damped harmonic oscillator driven to a
    target of 1.0. Underdamped springs pass 1.0 (overshoot) and ring;
    critically damped and overdamped springs approach 1.0 from below.
    """
    if t < 0:
        raise ValueError("t must be non-negative")
    if t == 0:
        return 0.0
    zeta = config.damping_ratio
    w = config.omega
    if zeta < 1.0:
        wd = w * math.sqrt(1.0 - zeta * zeta)
        decay = math.exp(-zeta * w * t)
        return 1.0 - decay * (
            math.cos(wd * t) + (zeta / math.sqrt(1.0 - zeta * zeta))
            * math.sin(wd * t)
        )
    if zeta == 1.0:
        return 1.0 - math.exp(-w * t) * (1.0 + w * t)
    r1 = -w * (zeta - math.sqrt(zeta * zeta - 1.0))
    r2 = -w * (zeta + math.sqrt(zeta * zeta - 1.0))
    return 1.0 - (r2 * math.exp(r1 * t) - r1 * math.exp(r2 * t)) / (r2 - r1)


def ease_in_out_cubic(t):
    """Cubic ease-in-out for fades and small moves; 0 at 0, 1 at 1."""
    if not 0.0 <= t <= 1.0:
        raise ValueError("t must be in [0, 1]")
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def sample_transition(config, duration_s=1.0, hz=90):
    """Sample a spring transition at the render rate.

    Returns a list of ``(time_s, progress)`` pairs, one per frame.
    """
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")
    if hz <= 0:
        raise ValueError("hz must be positive")
    frames = max(1, int(round(duration_s * hz)))
    return [
        (i / hz, spring_progress(i / hz, config)) for i in range(frames + 1)
    ]


def max_overshoot(config, duration_s=2.0, hz=90):
    """Largest amount a spring passes its target, as a fraction of travel."""
    samples = sample_transition(config, duration_s, hz)
    return max(0.0, max(p for _, p in samples) - 1.0)


def settle_time(config, tolerance=0.005, hz=90, max_s=5.0):
    """Seconds until the spring stays within ``tolerance`` of its target.

    A spring is settled when its position is inside the tolerance band
    and stays there; ringing underdamped springs take longer.
    """
    if tolerance <= 0:
        raise ValueError("tolerance must be positive")
    frames = int(round(max_s * hz))
    for i in range(frames + 1):
        t = i / hz
        if abs(1.0 - spring_progress(t, config)) > tolerance:
            continue
        # Confirm it stays settled for the next 10 frames.
        settled = all(
            abs(1.0 - spring_progress((i + k) / hz, config)) <= tolerance
            for k in range(1, 11)
        )
        if settled:
            return round(t, 3)
    raise ValueError("spring did not settle within max_s seconds")


# --- gesture input state machine -------------------------------------------

STATES = ("idle", "gaze_hover", "pinch_ready", "selected", "dismissed")

# (state, event) -> next state. Anything not listed is an illegal move.
TRANSITIONS = {
    ("idle", "gaze_enter"): "gaze_hover",
    ("idle", "voice_confirm"): "selected",
    ("gaze_hover", "gaze_leave"): "idle",
    ("gaze_hover", "pinch_start"): "pinch_ready",
    ("gaze_hover", "voice_confirm"): "selected",
    ("gaze_hover", "timeout"): "idle",
    ("pinch_ready", "pinch_end"): "selected",
    ("pinch_ready", "pinch_cancel"): "gaze_hover",
    ("pinch_ready", "gaze_leave"): "idle",
    ("selected", "dismiss"): "dismissed",
    ("selected", "gaze_leave"): "idle",
    ("dismissed", "gaze_enter"): "gaze_hover",
}


class GestureStateMachine:
    """Eye / hand / voice input for one spatial UI panel.

    Gaze hovers a panel, a hand pinch confirms the hovered panel, and a
    voice command can confirm it directly. The machine records every
    transition so a failed interaction can be replayed in a test.
    """

    def __init__(self):
        self.state = "idle"
        self.history = ["idle"]

    def send(self, event):
        """Apply ``event``; raises ValueError on an illegal transition."""
        key = (self.state, event)
        if key not in TRANSITIONS:
            raise ValueError(
                f"illegal gesture transition: {self.state} + {event}"
            )
        self.state = TRANSITIONS[key]
        self.history.append(self.state)
        return self.state

    def reset(self):
        self.state = "idle"
        self.history = ["idle"]
