"""Scene layout validation for spatial system UI.

A Scene holds the panels of one system experience (home view, control
centre, notification stack, ...). Validation enforces the ergonomic
rules a system-UI team applies before a layout ships:

* comfortable viewing distance (0.5 m - 3.0 m from the headset)
* readable angular size (at least 8 degrees wide)
* panels face the viewer (viewing angle under 45 degrees)
* no two panels overlap in 3D space (their bounding spheres must not
  intersect)
* vertical placement inside the comfortable eye band (-30 to +20 deg)
"""

import math
from dataclasses import dataclass, field

from .geometry import Panel, Vec3

VIEWER = Vec3(0.0, 0.0, 0.0)
MIN_DISTANCE_M = 0.5
MAX_DISTANCE_M = 3.0
MIN_ANGULAR_SIZE_DEG = 8.0
MAX_VIEWING_ANGLE_DEG = 45.0
MIN_ELEVATION_DEG = -30.0
MAX_ELEVATION_DEG = 20.0


@dataclass
class LayoutIssue:
    panel_id: str
    rule: str
    detail: str
    severity: str = "error"  # "error" blocks ship; "warning" is advisory


@dataclass
class Scene:
    name: str
    panels: list = field(default_factory=list)

    def add(self, panel):
        if any(p.panel_id == panel.panel_id for p in self.panels):
            raise ValueError(f"duplicate panel id: {panel.panel_id}")
        self.panels.append(panel)
        return self

    def _bounding_radius(self, panel):
        return math.sqrt((panel.width_m / 2.0) ** 2 + (panel.height_m / 2.0) ** 2)

    def validate(self):
        """Return every layout issue found, ordered by panel then rule."""
        issues = []
        for panel in self.panels:
            dist = panel.distance_from(VIEWER)
            if dist < MIN_DISTANCE_M:
                issues.append(LayoutIssue(
                    panel.panel_id, "min-distance",
                    f"panel is {dist:.2f} m from the viewer, closer than "
                    f"the {MIN_DISTANCE_M} m minimum", "error"))
            if dist > MAX_DISTANCE_M:
                issues.append(LayoutIssue(
                    panel.panel_id, "max-distance",
                    f"panel is {dist:.2f} m from the viewer, beyond the "
                    f"{MAX_DISTANCE_M} m maximum", "error"))
            angular = panel.angular_size_deg(VIEWER)
            if angular < MIN_ANGULAR_SIZE_DEG:
                issues.append(LayoutIssue(
                    panel.panel_id, "angular-size",
                    f"angular width {angular:.1f} deg is below the "
                    f"{MIN_ANGULAR_SIZE_DEG} deg readability minimum",
                    "warning"))
            angle = panel.viewing_angle_deg(VIEWER)
            if angle > MAX_VIEWING_ANGLE_DEG:
                issues.append(LayoutIssue(
                    panel.panel_id, "viewing-angle",
                    f"panel is turned {angle:.1f} deg away from the viewer, "
                    f"over the {MAX_VIEWING_ANGLE_DEG} deg limit", "error"))
            elev = math.degrees(math.atan2(panel.centre.y, -panel.centre.z))
            if elev < MIN_ELEVATION_DEG or elev > MAX_ELEVATION_DEG:
                issues.append(LayoutIssue(
                    panel.panel_id, "elevation",
                    f"elevation {elev:.1f} deg is outside the comfortable "
                    f"{MIN_ELEVATION_DEG} to {MAX_ELEVATION_DEG} deg band",
                    "warning"))
        for i, a in enumerate(self.panels):
            for b in self.panels[i + 1:]:
                gap = (a.centre - b.centre).length()
                needed = self._bounding_radius(a) + self._bounding_radius(b)
                if gap < needed:
                    issues.append(LayoutIssue(
                        f"{a.panel_id}+{b.panel_id}", "overlap",
                        f"panels overlap: centres {gap:.2f} m apart but "
                        f"bounding spheres need {needed:.2f} m", "error"))
        return issues

    def errors(self):
        return [i for i in self.validate() if i.severity == "error"]

    def is_shippable(self):
        return not self.errors()
