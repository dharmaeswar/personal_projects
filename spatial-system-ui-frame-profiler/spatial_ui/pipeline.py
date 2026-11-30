"""End-to-end run: build a scene, validate layout, hit-test, profile.

Reads a scene description (JSON) and produces a JSON report with the
layout issues, a gaze hit-test result, and the frame profile. The demo
scene in ``scenes/home-view.json`` is a three-panel system home view.
"""

import json
import sys

from spatial_ui.geometry import Panel, Vec3
from spatial_ui.hit_test import gaze_hit, gaze_toward
from spatial_ui.layout import Scene
from spatial_ui.profiler import profile


def load_scene(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    scene = Scene(name=data["name"])
    for item in data["panels"]:
        centre = Vec3(*item["centre"])
        scene.add(Panel(item["id"], centre, item["width_m"],
                        item["height_m"], item.get("yaw_deg", 0.0)))
    return scene, data


def run(scene_path, gaze_target=None, frames=90):
    scene, data = load_scene(scene_path)
    issues = scene.validate()
    hit = None
    if gaze_target is not None:
        target = Vec3(*gaze_target)
        hit = gaze_hit(Vec3(0.0, 0.0, 0.0), gaze_toward(target), scene.panels)
    stats = profile(scene, frames=frames)
    report = {
        "scene": scene.name,
        "panels": len(scene.panels),
        "shippable": scene.is_shippable(),
        "layout_issues": [
            {"panel": i.panel_id, "rule": i.rule,
             "severity": i.severity, "detail": i.detail}
            for i in issues
        ],
        "gaze_hit": (
            {"panel": hit.panel_id, "distance_m": round(hit.distance_m, 2),
             "local_x": round(hit.local_x, 2),
             "local_y": round(hit.local_y, 2)}
            if hit else None
        ),
        "frame_profile": stats.summary(),
    }
    return report


def main(argv):
    if len(argv) < 2:
        print("usage: run_demo.py <scene.json> [gaze_x gaze_y gaze_z]",
              file=sys.stderr)
        return 2
    gaze = None
    if len(argv) >= 5:
        gaze = [float(v) for v in argv[2:5]]
    report = run(argv[1], gaze_target=gaze)
    print(json.dumps(report, indent=2))
    return 0 if report["shippable"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
