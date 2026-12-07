"""Specs device-side feature delivery (Snap Specs extension).

Models the part of the Snap Specs role that the headset profiler does
not cover: a feature that is designed, implemented and operated across
three surfaces — the Specs device itself (standalone AR glasses), the
companion mobile app, and cloud services — plus the tighter frame and
power budgets a standalone pair of glasses has compared with a tethered
or wall-powered headset.

Honest scope: a Python model of the delivery and budgeting logic. There
is no SnapOS, no real Specs hardware, no real mobile app and no real
cloud service here. All timings are analytic cost models with seeded,
deterministic inputs, so the same feature always produces the same
report. C++ is the role's implementation language; this model is written
in Python, the author's verified language, and the C++ depth on the
author's record is studies-basis (BTech coursework), which is stated
plainly in the application notes rather than claimed here.
"""

import math
from dataclasses import dataclass

SURFACES = ("device", "mobile", "cloud")

# Standalone-glasses budgets: a pair of glasses cannot burn headset power.
SPECS_POWER_IDLE_W = 1.2       # glasses idle draw
SPECS_POWER_PER_PANEL_W = 0.25
SPECS_POWER_PER_GAZE_W = 0.01
SPECS_THERMAL_LIMIT_W = 2.5    # sustained power before throttling
SPECS_AMBIENT_C = 22.0
SPECS_THERMAL_PER_FRAME_C = 0.004

# Cloud fetch retries: fixed backoff, deterministic.
CLOUD_RETRY_BACKOFF_MS = 50.0


@dataclass
class SpecsFeature:
    """One product feature delivered across device, mobile and cloud."""

    feature_id: str
    name: str
    device_cost_ms: float = 4.0   # render + input on the glasses
    mobile_cost_ms: float = 3.0   # companion-app relay / pairing work
    cloud_cost_ms: float = 12.0   # lens-content fetch from the cloud
    payload_kb: float = 256.0
    max_retries: int = 2

    def __post_init__(self):
        if self.device_cost_ms < 0 or self.mobile_cost_ms < 0 or self.cloud_cost_ms < 0:
            raise ValueError("surface costs must be non-negative")
        if self.max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if self.payload_kb < 0:
            raise ValueError("payload_kb must be non-negative")


@dataclass
class DeliveryReport:
    feature_id: str
    device_ms: float
    mobile_ms: float
    cloud_ms: float
    cloud_attempts: int
    backoff_ms: float
    total_ms: float
    motion_to_photon_ms: float
    within_budget: bool
    delivered: bool

    def summary(self):
        return {
            "feature_id": self.feature_id,
            "device_ms": round(self.device_ms, 2),
            "mobile_ms": round(self.mobile_ms, 2),
            "cloud_ms": round(self.cloud_ms, 2),
            "cloud_attempts": self.cloud_attempts,
            "backoff_ms": round(self.backoff_ms, 2),
            "total_ms": round(self.total_ms, 2),
            "motion_to_photon_ms": round(self.motion_to_photon_ms, 2),
            "within_budget": self.within_budget,
            "delivered": self.delivered,
        }


def deliver_feature(feature, budgets, cloud_failures=0):
    """Deliver ``feature`` across device, mobile and cloud.

    ``budgets`` maps each surface name to a latency budget in ms.
    ``cloud_failures`` is how many cloud fetch attempts fail before one
    succeeds (seeded, deterministic — a stand-in for flaky connectivity).
    Each failed attempt costs the full cloud cost plus a fixed backoff.
    Delivery succeeds only when the cloud fetch succeeds inside
    ``max_retries`` and every surface stays inside its budget.
    """
    for surface in SURFACES:
        if surface not in budgets:
            raise ValueError(f"missing budget for surface {surface!r}")
        if budgets[surface] < 0:
            raise ValueError("budgets must be non-negative")
    if cloud_failures < 0:
        raise ValueError("cloud_failures must be non-negative")

    attempts = 0
    backoff_ms = 0.0
    cloud_ms = 0.0
    cloud_succeeded = False
    while True:
        attempts += 1
        cloud_ms += feature.cloud_cost_ms
        if attempts > cloud_failures:
            cloud_succeeded = True
            break  # this attempt succeeded
        if attempts > feature.max_retries:
            break  # out of retries; the last attempt also failed
        backoff_ms += CLOUD_RETRY_BACKOFF_MS

    total_ms = feature.device_cost_ms + feature.mobile_cost_ms + cloud_ms + backoff_ms
    within_budget = (
        feature.device_cost_ms <= budgets["device"]
        and feature.mobile_cost_ms <= budgets["mobile"]
        and cloud_ms <= budgets["cloud"]
    )
    # Motion-to-photon: device render dominates; mobile relay and the
    # cloud fetch sit outside the photon path once content is cached.
    motion_to_photon_ms = feature.device_cost_ms / 2.0 + 4.0
    return DeliveryReport(
        feature_id=feature.feature_id,
        device_ms=feature.device_cost_ms,
        mobile_ms=feature.mobile_cost_ms,
        cloud_ms=cloud_ms,
        cloud_attempts=attempts,
        backoff_ms=backoff_ms,
        total_ms=total_ms,
        motion_to_photon_ms=motion_to_photon_ms,
        within_budget=within_budget,
        delivered=cloud_succeeded and within_budget,
    )


@dataclass
class SpecsFrameStats:
    hz: int
    frames: int
    mean_frame_ms: float
    p95_frame_ms: float
    budget_ms: float
    over_budget_frames: int
    mean_power_w: float
    peak_temp_c: float
    throttled: bool

    @property
    def fits_budget(self):
        """Fits only if frames hold budget, it never throttles, and mean
        power stays inside the glasses' sustained thermal limit."""
        return (self.over_budget_frames == 0 and not self.throttled
                and self.mean_power_w <= SPECS_THERMAL_LIMIT_W)

    def summary(self):
        return {
            "hz": self.hz,
            "frames": self.frames,
            "mean_frame_ms": round(self.mean_frame_ms, 2),
            "p95_frame_ms": round(self.p95_frame_ms, 2),
            "frame_budget_ms": round(self.budget_ms, 2),
            "over_budget_frames": self.over_budget_frames,
            "mean_power_w": round(self.mean_power_w, 2),
            "peak_temp_c": round(self.peak_temp_c, 1),
            "throttled": self.throttled,
            "fits_budget": self.fits_budget,
        }


def specs_profile(scene, hz=60, frames=60, gaze_samples_per_frame=2,
                  ambient_temp_c=SPECS_AMBIENT_C):
    """Profile a scene against standalone-glasses budgets.

    Same cost model as the headset profiler (``profiler.profile``) but
    with the glasses' lower power draw and thermal limit, and a frame
    budget of 16.7 ms at 60 Hz (11.1 ms at 90 Hz). A scene that fits the
    90 Hz headset budget can still fail the glasses power budget.
    """
    if hz not in (60, 90, 120):
        raise ValueError("hz must be 60, 90 or 120")
    if frames <= 0:
        raise ValueError("frames must be positive")
    from spatial_ui.profiler import _frame_cost_ms

    budget_ms = 1000.0 / hz
    costs = []
    temp = ambient_temp_c
    peak_temp = temp
    power_samples = []
    over_budget = 0
    for frame in range(frames):
        samples = gaze_samples_per_frame + (1 if math.sin(frame / 6.0) > 0.5 else 0)
        cost = _frame_cost_ms(scene, samples)
        costs.append(cost)
        if cost > budget_ms:
            over_budget += 1
        power = (SPECS_POWER_IDLE_W
                 + SPECS_POWER_PER_PANEL_W * len(scene.panels)
                 + SPECS_POWER_PER_GAZE_W * samples)
        power_samples.append(power)
        if power > SPECS_THERMAL_LIMIT_W:
            temp += SPECS_THERMAL_PER_FRAME_C * (power - SPECS_THERMAL_LIMIT_W)
        else:
            temp = max(ambient_temp_c, temp - 0.001)
        peak_temp = max(peak_temp, temp)
    costs_sorted = sorted(costs)
    p95 = costs_sorted[max(0, int(math.ceil(0.95 * len(costs))) - 1)]
    return SpecsFrameStats(
        hz=hz,
        frames=frames,
        mean_frame_ms=sum(costs) / len(costs),
        p95_frame_ms=p95,
        budget_ms=budget_ms,
        over_budget_frames=over_budget,
        mean_power_w=sum(power_samples) / len(power_samples),
        peak_temp_c=peak_temp,
        throttled=peak_temp > ambient_temp_c + 5.0,
    )
