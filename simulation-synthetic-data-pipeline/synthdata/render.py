"""Analytic 2D render of a sampled scene.

This is deliberately NOT a game-engine render: each object is drawn as a
filled square into a depth map and a segmentation mask, nearer objects
overwriting farther ones (painter's algorithm). That is enough to exercise
the pipeline a synthetic-data engineer owns — frame generation, labels,
bounding boxes, schema checks, distribution checks — while staying honest
about what the code does: it produces analytic stand-in frames, not
photorealistic images.
"""

from __future__ import annotations

import numpy as np

from .scene import Scene

BACKGROUND_DEPTH_M = 100.0


def render(scene: Scene) -> dict:
    """Render one scene to depth map, segmentation mask and bounding boxes.

    Returns a dict with ``depth`` (float array, metres), ``mask`` (int
    array of class ids), ``bboxes`` (list of [x_min, y_min, x_max, y_max,
    class_id] in pixels, one per object, clipped to the frame) and the
    scene record itself.
    """
    cfg = scene.config
    depth = np.full((cfg.height, cfg.width), BACKGROUND_DEPTH_M, dtype=float)
    mask = np.zeros((cfg.height, cfg.width), dtype=int)
    bboxes = []
    # Objects arrive far-to-near, so nearer ones overwrite farther ones.
    for obj in scene.objects:
        half = obj.size
        x0 = max(0, int(round(obj.cx - half)))
        x1 = min(cfg.width, int(round(obj.cx + half)))
        y0 = max(0, int(round(obj.cy - half)))
        y1 = min(cfg.height, int(round(obj.cy + half)))
        if x1 <= x0 or y1 <= y0:
            continue
        depth[y0:y1, x0:x1] = obj.depth_m
        mask[y0:y1, x0:x1] = obj.class_id
        bboxes.append([x0, y0, x1, y1, obj.class_id])
    return {
        "scene": scene.to_dict(),
        "depth": depth,
        "mask": mask,
        "bboxes": bboxes,
    }


def frame_to_jsonable(frame: dict) -> dict:
    """Convert a rendered frame to JSON-safe structures for export."""
    return {
        "scene": frame["scene"],
        "depth": frame["depth"].tolist(),
        "mask": frame["mask"].tolist(),
        "bboxes": frame["bboxes"],
    }


def frame_from_jsonable(data: dict) -> dict:
    """Inverse of :func:`frame_to_jsonable` (round-trip for export tests)."""
    return {
        "scene": data["scene"],
        "depth": np.array(data["depth"], dtype=float),
        "mask": np.array(data["mask"], dtype=int),
        "bboxes": data["bboxes"],
    }
