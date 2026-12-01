"""Weather and sensor-noise models.

Weather is a plain config object so the same scene can be simulated
clear, in rain, or in fog and the differences measured. The models
are deliberately simple and stated in the README: rain attenuates
lidar intensity with range, fog caps the camera's visible range and
washes out contrast, and every sensor gets Gaussian range/intensity
noise plus a dropout model.
"""

import math
import random


class Weather:
    """Clear / rain / fog conditions with their sensor effects."""

    def __init__(self, kind="clear", rain_mm_h=0.0, fog_visibility_m=None):
        self.kind = kind
        self.rain_mm_h = float(rain_mm_h)
        self.fog_visibility_m = fog_visibility_m  # None = unlimited

    @classmethod
    def clear(cls):
        return cls("clear")

    @classmethod
    def rain(cls, mm_h=10.0):
        return cls("rain", rain_mm_h=mm_h)

    @classmethod
    def fog(cls, visibility_m=40.0):
        return cls("fog", fog_visibility_m=visibility_m)

    def lidar_attenuation(self, range_m):
        """Intensity multiplier for a lidar return at this range.

        Rain: Beer-Lambert style falloff, stronger with range and
        rain rate. Clear weather returns 1.0.
        """
        if self.kind != "rain":
            return 1.0
        # 10 mm/h rain -> ~0.02 /m extinction, calibrated so a 50 m
        # return keeps ~37% of its intensity.
        extinction = 0.002 * self.rain_mm_h
        return math.exp(-extinction * range_m)

    def lidar_dropout_prob(self, range_m):
        """Extra drop probability for a lidar return (rain scatters)."""
        if self.kind != "rain":
            return 0.0
        return min(0.5, 0.002 * self.rain_mm_h * range_m / 10.0)

    def camera_contrast(self, range_m):
        """Contrast multiplier for a camera pixel at this range."""
        if self.kind != "fog" or self.fog_visibility_m is None:
            return 1.0
        # Fog washes out contrast exponentially toward the visibility
        # limit; beyond it the pixel is pure fog grey.
        return math.exp(-3.0 * range_m / self.fog_visibility_m)


def gaussian(rng, sigma):
    """One Gaussian sample with the given std dev (0 if sigma is 0)."""
    return rng.gauss(0.0, sigma) if sigma > 0 else 0.0


def make_rng(seed):
    return random.Random(seed)
