"""Frame-time / latency / power / thermal profiling.

A spatial system UI must hold a steady frame rate (90 Hz target, so a
11.1 ms frame budget) while staying inside power and thermal limits.
This module simulates one render loop over a scene: each visible panel
contributes draw cost, each gaze interaction contributes input cost,
and the totals are checked against the budget. Results are fully
deterministic for a given scene and frame count.
"""

import math
from dataclasses import dataclass, field

TARGET_HZ = 90
FRAME_BUDGET_MS = 1000.0 / TARGET_HZ  # 11.1 ms at 90 Hz
BASE_FRAME_MS = 2.0       # compositor + system overhead per frame
PANEL_DRAW_MS = 0.9       # per visible panel (shading + compositing)
PANEL_PIXEL_MS = 0.35     # per megapixel of panel area rendered
GAZE_SAMPLE_MS = 0.15     # per gaze sample processed in the frame
POWER_IDLE_W = 3.0        # headset idle draw
POWER_PER_PANEL_W = 0.45
POWER_PER_GAZE_W = 0.02
THERMAL_LIMIT_W = 8.0     # sustained power before thermal throttling
THERMAL_PER_FRAME_C = 0.004  # temperature rise per frame above the limit


@dataclass
class FrameStats:
    frames: int
    mean_frame_ms: float
    p95_frame_ms: float
    budget_ms: float
    over_budget_frames: int
    mean_latency_ms: float
    mean_power_w: float
    peak_temp_c: float
    throttled: bool

    @property
    def dropped_frames(self):
        """Frames that missed the budget and would visibly stutter."""
        return self.over_budget_frames

    def summary(self):
        return {
            "frames": self.frames,
            "mean_frame_ms": round(self.mean_frame_ms, 2),
            "p95_frame_ms": round(self.p95_frame_ms, 2),
            "frame_budget_ms": round(self.budget_ms, 2),
            "over_budget_frames": self.over_budget_frames,
            "mean_latency_ms": round(self.mean_latency_ms, 2),
            "mean_power_w": round(self.mean_power_w, 2),
            "peak_temp_c": round(self.peak_temp_c, 1),
            "throttled": self.throttled,
        }


def _panel_pixels(panel):
    """Rendered pixels for a panel at 100 px per metre, in megapixels."""
    return (panel.width_m * 100.0) * (panel.height_m * 100.0) / 1_000_000


def _frame_cost_ms(scene, gaze_samples):
    cost = BASE_FRAME_MS
    for panel in scene.panels:
        cost += PANEL_DRAW_MS + PANEL_PIXEL_MS * _panel_pixels(panel)
    cost += GAZE_SAMPLE_MS * gaze_samples
    return cost


def profile(scene, frames=90, gaze_samples_per_frame=2, ambient_temp_c=22.0):
    """Simulate ``frames`` render-loop frames and return FrameStats."""
    if frames <= 0:
        raise ValueError("frames must be positive")
    costs = []
    temp = ambient_temp_c
    peak_temp = temp
    power_samples = []
    over_budget = 0
    for frame in range(frames):
        # Gaze load varies smoothly across the run (a sine sweep), so the
        # profile is deterministic but not flat.
        samples = gaze_samples_per_frame + (1 if math.sin(frame / 6.0) > 0.5 else 0)
        cost = _frame_cost_ms(scene, samples)
        costs.append(cost)
        if cost > FRAME_BUDGET_MS:
            over_budget += 1
        power = (POWER_IDLE_W + POWER_PER_PANEL_W * len(scene.panels)
                 + POWER_PER_GAZE_W * samples)
        power_samples.append(power)
        if power > THERMAL_LIMIT_W:
            temp += THERMAL_PER_FRAME_C * (power - THERMAL_LIMIT_W)
        else:
            temp = max(ambient_temp_c, temp - 0.001)
        peak_temp = max(peak_temp, temp)
    costs_sorted = sorted(costs)
    p95 = costs_sorted[max(0, int(math.ceil(0.95 * len(costs))) - 1)]
    mean_power = sum(power_samples) / len(power_samples)
    return FrameStats(
        frames=frames,
        mean_frame_ms=sum(costs) / len(costs),
        p95_frame_ms=p95,
        budget_ms=FRAME_BUDGET_MS,
        over_budget_frames=over_budget,
        # Motion-to-photon latency: half a frame plus input processing.
        mean_latency_ms=sum(costs) / len(costs) / 2.0 + 4.0,
        mean_power_w=mean_power,
        peak_temp_c=peak_temp,
        throttled=peak_temp > ambient_temp_c + 5.0,
    )
