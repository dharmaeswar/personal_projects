"""3D scene primitives for synthetic sensor simulation.

A scene is a ground plane plus a list of axis-aligned boxes (vehicles,
pedestrians, buildings). Every box carries the physical properties a
sensor model needs: diffuse reflectance for camera/lidar intensity,
radar cross-section for radar returns, and a velocity vector so radar
can report Doppler. All coordinates are metres, in a right-handed
world frame with +Z up and the ego sensor at the origin.
"""

import math
import random

# Object classes the demo scene uses. Keep this closed: the evaluator
# and the downstream detector both key off these labels.
VEHICLE = "vehicle"
PEDESTRIAN = "pedestrian"
BUILDING = "building"


class Box:
    """An axis-aligned box with sensor-relevant physical properties."""

    def __init__(self, label, center, size, velocity=(0.0, 0.0, 0.0),
                 reflectance=0.5, rcs=10.0, obj_id=None):
        self.label = label
        self.center = tuple(float(v) for v in center)
        self.size = tuple(float(v) for v in size)
        self.velocity = tuple(float(v) for v in velocity)
        self.reflectance = float(reflectance)  # 0..1 diffuse reflectance
        self.rcs = float(rcs)  # radar cross-section, m^2
        self.obj_id = obj_id

    @property
    def min_corner(self):
        return tuple(c - s / 2.0 for c, s in zip(self.center, self.size))

    @property
    def max_corner(self):
        return tuple(c + s / 2.0 for c, s in zip(self.center, self.size))

    @property
    def corners(self):
        lo, hi = self.min_corner, self.max_corner
        return [(x, y, z) for x in (lo[0], hi[0])
                for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]

    def contains(self, point):
        lo, hi = self.min_corner, self.max_corner
        return all(lo[i] <= point[i] <= hi[i] for i in range(3))


class Scene:
    """Ground plane plus boxes, with a seeded demo scene builder."""

    def __init__(self, boxes=()):
        self.boxes = list(boxes)

    def add(self, box):
        self.boxes.append(box)

    def ground_z(self):
        return 0.0

    @classmethod
    def demo_scene(cls, seed=7):
        """A small urban intersection, seeded so runs are reproducible.

        Ego sensor at the origin looking down +X. Two vehicles ahead
        (one moving away, one crossing), one pedestrian, one building
        wall on the right that occludes part of the scene.
        """
        rng = random.Random(seed)
        boxes = [
            Box(VEHICLE, (18.0, -1.5, 1.0), (4.4, 1.9, 1.6),
                velocity=(6.0, 0.0, 0.0), reflectance=0.55, rcs=100.0,
                obj_id="veh-lead"),
            Box(VEHICLE, (26.0, 4.0, 1.0), (4.2, 1.8, 1.5),
                velocity=(0.0, -3.0, 0.0), reflectance=0.45, rcs=80.0,
                obj_id="veh-cross"),
            Box(PEDESTRIAN, (12.0, 2.5, 0.9), (0.5, 0.5, 1.8),
                velocity=(0.0, 1.2, 0.0), reflectance=0.35, rcs=1.0,
                obj_id="ped-1"),
            Box(BUILDING, (35.0, -12.0, 6.0), (10.0, 2.0, 12.0),
                velocity=(0.0, 0.0, 0.0), reflectance=0.7, rcs=500.0,
                obj_id="bldg-1"),
        ]
        # A parked car far to the left, partly hidden behind the lead car.
        boxes.append(Box(VEHICLE, (30.0, -6.5, 1.0), (4.0, 1.8, 1.5),
                         velocity=(0.0, 0.0, 0.0), reflectance=0.5,
                         rcs=90.0, obj_id="veh-parked"))
        # Jitter the lead vehicle's lateral offset a little per seed so
        # the demo is not a single hard-coded frame.
        boxes[0].center = (18.0, -1.5 + (rng.random() - 0.5) * 0.4, 1.0)
        return cls(boxes)
