#!/usr/bin/env python3
"""Specs demo: profile a scene on standalone-glasses budgets, deliver a
Lens feature across device / mobile / cloud, and pin it to a spatial
anchor. Prints one JSON report.

Usage:
    python run_specs_demo.py scenes/home-view.json
"""

import json
import sys

from spatial_ui.anchor_store import Anchor, AnchorStore
from spatial_ui.geometry import Vec3
from spatial_ui.pipeline import load_scene
from spatial_ui.specs_device import SpecsFeature, deliver_feature, specs_profile

BUDGETS = {"device": 8.0, "mobile": 10.0, "cloud": 30.0}


def run(scene_path):
    scene, _ = load_scene(scene_path)
    profile60 = specs_profile(scene, hz=60, frames=60)
    profile90 = specs_profile(scene, hz=90, frames=60)

    feature = SpecsFeature("lens-place", "Place a Lens in the room",
                           device_cost_ms=4.0, mobile_cost_ms=3.0,
                           cloud_cost_ms=12.0, payload_kb=256.0)
    delivery = deliver_feature(feature, BUDGETS, cloud_failures=1)

    store = AnchorStore()
    store.insert(Anchor("sofa", Vec3(0.0, 0.0, -2.0), (1.0, 0.0, 0.0),
                        tags=("furniture", "living-room"), surface="device"))
    store.insert(Anchor("table", Vec3(1.0, 0.0, -2.0), (0.9, 0.1, 0.0),
                        tags=("furniture",), surface="cloud"))
    nearest = store.nearest((1.0, 0.0, 0.0), k=2)

    return {
        "scene": scene.name,
        "panels": len(scene.panels),
        "specs_profile_60hz": profile60.summary(),
        "specs_profile_90hz": profile90.summary(),
        "delivery": delivery.summary(),
        "anchors": len(store),
        "nearest_anchor": [
            {"anchor_id": aid, "score": round(score, 3)}
            for aid, score in nearest
        ],
    }


def main(argv):
    if len(argv) < 2:
        print("usage: run_specs_demo.py <scene.json>", file=sys.stderr)
        return 2
    print(json.dumps(run(argv[1]), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
