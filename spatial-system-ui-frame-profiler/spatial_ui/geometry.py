"""3D geometry primitives for spatial UI panels.

A panel is a rectangle floating in space, defined by its centre, its
width/height in metres, and a yaw angle (rotation around the vertical
axis). The viewer (headset) sits at the origin looking down -Z, the
convention used by visionOS / RealityKit scenes.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Vec3:
    x: float
    y: float
    z: float

    def __add__(self, other):
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def scale(self, factor):
        return Vec3(self.x * factor, self.y * factor, self.z * factor)

    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def length(self):
        return math.sqrt(self.dot(self))

    def normalized(self):
        n = self.length()
        if n == 0:
            raise ValueError("cannot normalize a zero-length vector")
        return self.scale(1.0 / n)


@dataclass
class Panel:
    """A rectangular system-UI panel floating in space."""

    panel_id: str
    centre: Vec3
    width_m: float
    height_m: float
    yaw_deg: float = 0.0  # rotation around Y; 0 faces the viewer

    def __post_init__(self):
        if self.width_m <= 0 or self.height_m <= 0:
            raise ValueError("panel width and height must be positive")
        if not (-180.0 <= self.yaw_deg <= 180.0):
            raise ValueError("yaw must be within [-180, 180] degrees")

    def normal(self):
        """Unit normal pointing out of the panel face (toward viewer)."""
        yaw = math.radians(self.yaw_deg)
        return Vec3(math.sin(yaw), 0.0, math.cos(yaw))

    def right(self):
        """Unit vector along the panel's local +X (right edge direction)."""
        yaw = math.radians(self.yaw_deg)
        return Vec3(math.cos(yaw), 0.0, -math.sin(yaw))

    def up(self):
        return Vec3(0.0, 1.0, 0.0)

    def corners(self):
        """Four corners in world space, counter-clockwise from top-left."""
        r = self.right().scale(self.width_m / 2.0)
        u = self.up().scale(self.height_m / 2.0)
        c = self.centre
        return [
            c - r + u,
            c + r + u,
            c + r - u,
            c - r - u,
        ]

    def distance_from(self, point):
        """Straight-line distance from a point (e.g. the headset) to centre."""
        return (self.centre - point).length()

    def angular_size_deg(self, point):
        """Angular width of the panel as seen from a point, in degrees."""
        d = self.distance_from(point)
        if d == 0:
            raise ValueError("viewer is at the panel centre")
        return math.degrees(2.0 * math.atan(self.width_m / 2.0 / d))

    def viewing_angle_deg(self, point):
        """Angle between the panel normal and the viewer direction.

        0 means the panel faces the viewer squarely; 90 means edge-on.
        """
        to_viewer = (point - self.centre).normalized()
        cos_angle = max(-1.0, min(1.0, self.normal().dot(to_viewer)))
        return math.degrees(math.acos(cos_angle))
