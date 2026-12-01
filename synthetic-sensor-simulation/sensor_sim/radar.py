"""Radar simulation: per-object returns with Doppler and occlusion.

Unlike the lidar, radar reports one return per visible object (not
per ray): range, azimuth, radial velocity from the object's velocity
relative to the sensor, and received power from radar cross-section
with a 1/r^4 falloff. A return is dropped when another box lies
between the sensor and the object centre along the same ray, which
is the occlusion model. Noise is Gaussian on range and velocity.
"""

import math

from .geometry import ray_box, dot, sub, norm, unit
from .weather import gaussian


class Radar:
    def __init__(self, origin=(0.0, 0.0, 1.0), max_range=120.0,
                 range_noise_sigma=0.15, velocity_noise_sigma=0.1):
        self.origin = tuple(float(v) for v in origin)
        self.max_range = float(max_range)
        self.range_noise_sigma = float(range_noise_sigma)
        self.velocity_noise_sigma = float(velocity_noise_sigma)

    def scan(self, scene, weather, rng):
        """One return per visible object. Returns a list of dicts."""
        returns = []
        for box in scene.boxes:
            to_obj = sub(box.center, self.origin)
            range_m = norm(to_obj)
            if range_m > self.max_range or range_m == 0.0:
                continue
            direction = unit(to_obj)
            if self._occluded(scene, direction, range_m, box):
                continue
            radial_velocity = dot(box.velocity, direction)
            power = box.rcs / max(range_m, 1.0) ** 4
            power *= 1e4  # scale so a 100 m^2 car at 20 m reads ~1.0
            returns.append({
                "obj_id": box.obj_id,
                "label": box.label,
                "range_m": range_m + gaussian(rng,
                                              self.range_noise_sigma),
                "azimuth_deg": math.degrees(math.atan2(to_obj[1],
                                                       to_obj[0])),
                "radial_velocity_m_s": radial_velocity + gaussian(
                    rng, self.velocity_noise_sigma),
                "power": min(1.0, power),
            })
        return returns

    def _occluded(self, scene, direction, range_m, target):
        """True when another box is hit strictly before the target."""
        for box in scene.boxes:
            if box is target:
                continue
            t = ray_box(self.origin, direction, box)
            if t is not None and t < range_m - 0.5:
                return True
        return False
