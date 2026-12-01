"""Pinhole camera simulation: rasterize the scene into an image.

For each pixel, a ray is cast through the pinhole. The nearest box
(or the ground plane) wins the depth buffer; the pixel shade comes
from the surface reflectance and the angle between the face normal
and a fixed sun direction, then fog contrast and Gaussian noise are
applied. This is a rasterizer-style synthetic image, not a NeRF or
Gaussian-splatting render — the README says so plainly.
"""

import math

from .geometry import ray_box, ray_plane_z, face_normal, ray_point, dot, unit
from .weather import gaussian

# Fixed sun direction (unit vector pointing from the sun toward the scene).
SUN_DIR = unit((-0.4, 0.3, -0.85))
SKY_GREY = 0.75   # background / sky shade
GROUND_GREY = 0.35


class Camera:
    def __init__(self, width=64, height=48, fov_deg=70.0,
                 origin=(0.0, 0.0, 1.5), noise_sigma=0.02):
        self.width = int(width)
        self.height = int(height)
        self.origin = tuple(float(v) for v in origin)
        self.noise_sigma = float(noise_sigma)
        half = math.tan(math.radians(fov_deg) / 2.0)
        self.aspect = self.width / self.height
        self.fx = 1.0 / half
        self.fy = 1.0 / half

    def pixel_ray(self, px, py):
        """Unit ray through pixel (px, py), camera looking down +X."""
        ndc_x = (2.0 * (px + 0.5) / self.width - 1.0) * self.aspect
        ndc_y = 1.0 - 2.0 * (py + 0.5) / self.height
        # Camera frame: forward +X, right -Y, up +Z.
        return unit((1.0, -ndc_x / self.fx, ndc_y / self.fy))

    def render(self, scene, weather, rng):
        """Return (image, depth) as row-major grids of floats.

        image: shade 0..1 per pixel. depth: metres to the nearest
        surface, or None where the ray hits nothing (sky).
        """
        image, depth = [], []
        for py in range(self.height):
            img_row, dep_row = [], []
            for px in range(self.width):
                direction = self.pixel_ray(px, py)
                best_t, best_box = None, None
                for box in scene.boxes:
                    t = ray_box(self.origin, direction, box)
                    if t is not None and (best_t is None or t < best_t):
                        best_t, best_box = t, box
                ground_t = ray_plane_z(self.origin, direction,
                                       scene.ground_z())
                if ground_t is not None and (best_t is None
                                             or ground_t < best_t):
                    best_t, best_box = ground_t, None
                if best_t is None:
                    img_row.append(SKY_GREY)
                    dep_row.append(None)
                    continue
                if best_box is None:
                    shade = GROUND_GREY
                else:
                    normal = face_normal(self.origin, direction,
                                         best_box, best_t)
                    lambert = max(0.0, -dot(normal, SUN_DIR))
                    shade = best_box.reflectance * (0.25 + 0.75 * lambert)
                shade *= weather.camera_contrast(best_t)
                shade += gaussian(rng, self.noise_sigma)
                img_row.append(min(1.0, max(0.0, shade)))
                dep_row.append(best_t)
            image.append(img_row)
            depth.append(dep_row)
        return image, depth
