"""Gaze / pointer hit-testing for spatial UI panels.

A gaze ray starts at the headset origin and travels in a direction.
A panel is hit when the ray crosses its plane inside its rectangle.
The closest hit wins, which is how a system UI decides which panel a
gaze or pointer is aimed at. Occlusion is handled by distance: a nearer
panel hides a farther one behind it.
"""

import math
from dataclasses import dataclass

from .geometry import Vec3


@dataclass
class Hit:
    panel_id: str
    distance_m: float
    local_x: float  # -1 (left edge) to +1 (right edge)
    local_y: float  # -1 (bottom edge) to +1 (top edge)

    def is_centre(self, margin=0.25):
        """True when the hit lands near the middle of the panel."""
        return abs(self.local_x) <= margin and abs(self.local_y) <= margin


def _ray_panel_hit(origin, direction, panel):
    """Hit for one panel, or None. Returns (distance, local_x, local_y)."""
    normal = panel.normal()
    denom = direction.dot(normal)
    if abs(denom) < 1e-9:
        return None  # ray parallel to the panel
    t = (panel.centre - origin).dot(normal) / denom
    if t <= 0:
        return None  # panel is behind the ray origin
    point = origin + direction.scale(t)
    offset = point - panel.centre
    lx = offset.dot(panel.right()) / (panel.width_m / 2.0)
    ly = offset.dot(panel.up()) / (panel.height_m / 2.0)
    if abs(lx) > 1.0 or abs(ly) > 1.0:
        return None  # ray crosses the plane outside the rectangle
    return t, lx, ly


def gaze_hit(origin, direction, panels):
    """Closest panel hit by a gaze ray, or None when nothing is hit."""
    direction = direction.normalized()
    best = None
    for panel in panels:
        result = _ray_panel_hit(origin, direction, panel)
        if result is None:
            continue
        distance, lx, ly = result
        if best is None or distance < best.distance_m:
            best = Hit(panel.panel_id, distance, lx, ly)
    return best


def gaze_toward(target, origin=None):
    """Unit direction from the origin toward a world-space target point."""
    origin = origin or Vec3(0.0, 0.0, 0.0)
    return (target - origin).normalized()


def dwell_hits(origin, directions, panels, dwell_frames=3):
    """Stable target from a stream of gaze directions.

    Returns the panel id that is hit in at least ``dwell_frames``
    consecutive samples, or None. A single stray sample does not count
    as a selection, which mirrors dwell-based gaze selection in system UI.
    """
    streak_panel = None
    streak = 0
    for direction in directions:
        hit = gaze_hit(origin, direction, panels)
        panel_id = hit.panel_id if hit else None
        if panel_id is not None and panel_id == streak_panel:
            streak += 1
        else:
            streak_panel = panel_id
            streak = 1 if panel_id is not None else 0
        if streak >= dwell_frames:
            return panel_id
    return None
