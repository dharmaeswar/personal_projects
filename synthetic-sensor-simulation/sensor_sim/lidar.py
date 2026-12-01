"""Rotating lidar simulation: ray-cast a scan grid over the scene.

The sensor sweeps azimuth and elevation. Each ray returns the
nearest hit, with intensity from the surface reflectance, a 1/r^2
falloff, and weather attenuation; range noise is Gaussian and drops
grow with range and rain. Returns are (x, y, z, intensity, obj_id)
in the sensor frame, or None for a missed ray. Occlusion is free:
the nearest hit wins, so a nearer box hides what is behind it.
"""

import math

from .geometry import ray_box, ray_plane_z, ray_point, unit
from .weather import gaussian


class Lidar:
    def __init__(self, origin=(0.0, 0.0, 1.5), max_range=80.0,
                 azimuth_steps=360, elevation_deg=(-12.0, -9.0, -6.0,
                                                   -3.0, 0.0, 3.0, 6.0),
                 range_noise_sigma=0.03, intensity_noise_sigma=0.02):
        # 1-degree azimuth steps: at 18 m neighbouring rays are ~0.3 m
        # apart, so points on one vehicle link into a cluster. A
        # 5-degree grid left same-object points > 1.5 m apart and the
        # downstream detector found nothing — the tests caught that.
        self.origin = tuple(float(v) for v in origin)
        self.max_range = float(max_range)
        self.azimuth_steps = int(azimuth_steps)
        self.elevation_deg = tuple(float(v) for v in elevation_deg)
        self.range_noise_sigma = float(range_noise_sigma)
        self.intensity_noise_sigma = float(intensity_noise_sigma)

    def scan(self, scene, weather, rng):
        """Full sweep. Returns a list of point dicts (misses excluded)."""
        points = []
        for az_i in range(self.azimuth_steps):
            azimuth = 2.0 * math.pi * az_i / self.azimuth_steps
            for elev_deg in self.elevation_deg:
                elevation = math.radians(elev_deg)
                direction = unit((math.cos(elevation) * math.cos(azimuth),
                                  math.cos(elevation) * math.sin(azimuth),
                                  math.sin(elevation)))
                hit = self._cast(scene, direction)
                if hit is None:
                    continue
                t, box = hit
                if t > self.max_range:
                    continue
                if rng.random() < weather.lidar_dropout_prob(t):
                    continue
                intensity = self._intensity(box, t, weather, rng)
                noisy_t = t + gaussian(rng, self.range_noise_sigma)
                p = ray_point(self.origin, direction, max(0.0, noisy_t))
                points.append({
                    "x": p[0], "y": p[1], "z": p[2],
                    "intensity": intensity,
                    "range_m": noisy_t,
                    "obj_id": box.obj_id if box is not None else "ground",
                })
        return points

    def _cast(self, scene, direction):
        """Nearest hit as (t, box) with box None for the ground plane."""
        best_t, best_box = None, None
        for box in scene.boxes:
            t = ray_box(self.origin, direction, box)
            if t is not None and (best_t is None or t < best_t):
                best_t, best_box = t, box
        ground_t = ray_plane_z(self.origin, direction, scene.ground_z())
        if ground_t is not None and (best_t is None or ground_t < best_t):
            best_t, best_box = ground_t, None
        return None if best_t is None else (best_t, best_box)

    def _intensity(self, box, t, weather, rng):
        reflectance = 0.3 if box is None else box.reflectance
        # 1/r^2 falloff, normalised so a 10 m return is ~full strength.
        base = reflectance * (10.0 / max(t, 1.0)) ** 2
        base *= weather.lidar_attenuation(t)
        base += gaussian(rng, self.intensity_noise_sigma)
        return min(1.0, max(0.0, base))
