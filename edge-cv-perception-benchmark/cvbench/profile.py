"""Edge-budget profiler for a CV perception pipeline.

Models the four resources the Qualcomm role calls out — memory, compute,
power and bandwidth — for each pipeline stage, and checks them against a
mobile/embedded budget (Snapdragon-class defaults). The model is analytic,
not measured on hardware: MAC counts come from the algorithm parameters,
power from energy-per-MAC and energy-per-byte constants.
"""

from dataclasses import dataclass, field

# Energy model constants (typical published figures for mobile NPUs).
PJ_PER_MAC = 1.0        # pJ per multiply-accumulate
PJ_PER_BYTE_DRAM = 100.0  # pJ per byte moved to/from DRAM


@dataclass
class StageCost:
    name: str
    macs: float          # multiply-accumulates per frame
    bytes_moved: float   # DRAM bytes per frame
    peak_memory_bytes: float

    @property
    def power_mw(self):
        # Power at the configured frame rate is computed by the profiler;
        # this is energy per frame in mJ.
        return (self.macs * PJ_PER_MAC + self.bytes_moved * PJ_PER_BYTE_DRAM) / 1e9


@dataclass
class EdgeBudget:
    power_mw: float = 2000.0
    memory_bytes: float = 512 * 1024 * 1024
    bandwidth_gbps: float = 10.0
    fps: float = 30.0


@dataclass
class ProfileReport:
    stages: list
    budget: EdgeBudget = field(default_factory=EdgeBudget)

    @property
    def total_power_mw(self):
        return sum(s.power_mw for s in self.stages) * self.budget.fps

    @property
    def peak_memory_bytes(self):
        return sum(s.peak_memory_bytes for s in self.stages)

    @property
    def bandwidth_gbps(self):
        total_bytes = sum(s.bytes_moved for s in self.stages)
        return total_bytes * self.budget.fps * 8 / 1e9

    def checks(self):
        return {
            "power_within_budget": self.total_power_mw <= self.budget.power_mw,
            "memory_within_budget": self.peak_memory_bytes <= self.budget.memory_bytes,
            "bandwidth_within_budget": self.bandwidth_gbps <= self.budget.bandwidth_gbps,
        }

    @property
    def within_budget(self):
        return all(self.checks().values())

    def summary(self):
        lines = [f"Edge profile @ {self.budget.fps:.0f} fps "
                 f"(budget {self.budget.power_mw:.0f} mW, "
                 f"{self.budget.memory_bytes / 1e6:.0f} MB, "
                 f"{self.budget.bandwidth_gbps:.0f} GB/s):"]
        for s in self.stages:
            lines.append(f"  {s.name}: {s.macs / 1e6:.2f} MMAC/frame, "
                         f"{s.bytes_moved / 1e3:.0f} KB moved, "
                         f"{s.peak_memory_bytes / 1e3:.0f} KB peak")
        lines.append(f"  Total power: {self.total_power_mw:.1f} mW")
        lines.append(f"  Peak memory: {self.peak_memory_bytes / 1e6:.2f} MB")
        lines.append(f"  Bandwidth: {self.bandwidth_gbps:.2f} GB/s")
        for k, v in self.checks().items():
            lines.append(f"  {k}: {'PASS' if v else 'FAIL'}")
        return "\n".join(lines)


def stereo_stage(width, height, max_disparity, window):
    """SAD block matching: one window compare per pixel per disparity."""
    macs = width * height * max_disparity * window * window
    frame_bytes = width * height * 2  # two 8-bit input images
    disp_bytes = width * height * 2   # 16-bit disparity map
    return StageCost("stereo disparity", macs, frame_bytes + disp_bytes,
                     frame_bytes + disp_bytes)


def flow_stage(width, height, n_points, window, iterations):
    """Lucas-Kanade: gradient products and a 2x2 solve per point per iteration."""
    macs = n_points * window * window * iterations * 8
    frame_bytes = 2 * width * height  # two frames held for It
    return StageCost("optical flow (LK)", macs, frame_bytes, frame_bytes)


def vo_stage(n_landmarks):
    """Triangulation (SVD per point, modelled) + Kabsch alignment."""
    macs = n_landmarks * 4000
    cloud_bytes = n_landmarks * 3 * 8 * 2
    return StageCost("visual odometry", macs, cloud_bytes, cloud_bytes * 2)


def profile_pipeline(width=320, height=240, max_disparity=40, window=7,
                     n_points=60, fps=30.0, budget=None):
    stages = [
        stereo_stage(width, height, max_disparity, window),
        flow_stage(width, height, n_points, window, iterations=3),
        vo_stage(n_points),
    ]
    return ProfileReport(stages, budget or EdgeBudget(fps=fps))
