"""Validation and distribution checks for generated frames.

Two layers, matching how a synthetic dataset is actually gated before it
reaches ML training:

1. Per-frame schema checks — shapes, class ids, bounding boxes inside the
   frame, depth finite and non-negative. A frame that fails any of these
   is rejected, not silently shipped.
2. Dataset-level distribution checks — label balance and coverage across
   classes, weather and lighting, plus a drift check of label shares
   against a reference distribution.
"""

from __future__ import annotations

import numpy as np

from .scene import CLASSES


class FrameValidationError(ValueError):
    """Raised when a generated frame fails a schema check."""


def validate_frame(frame: dict, width: int, height: int) -> list:
    """Check one rendered frame; returns a list of problems (empty = valid).

    Raises nothing — callers decide whether to reject or just report.
    """
    problems = []
    depth = frame["depth"]
    mask = frame["mask"]
    if depth.shape != (height, width):
        problems.append(f"depth shape {depth.shape} != {(height, width)}")
    if mask.shape != (height, width):
        problems.append(f"mask shape {mask.shape} != {(height, width)}")
    if not np.all(np.isfinite(depth)):
        problems.append("depth contains non-finite values")
    if np.any(depth < 0):
        problems.append("depth contains negative values")
    bad_ids = sorted(set(np.unique(mask).tolist()) - set(range(len(CLASSES))))
    if bad_ids:
        problems.append(f"mask contains unknown class ids {bad_ids}")
    for i, bbox in enumerate(frame["bboxes"]):
        x0, y0, x1, y1, class_id = bbox
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            problems.append(f"bbox {i} {bbox} outside frame {width}x{height}")
        if class_id not in range(len(CLASSES)):
            problems.append(f"bbox {i} has unknown class id {class_id}")
        if class_id == 0:
            problems.append(f"bbox {i} labels background as an object")
    return problems


def check_frame(frame: dict, width: int, height: int) -> None:
    """Validate one frame, raising :class:`FrameValidationError` on failure."""
    problems = validate_frame(frame, width, height)
    if problems:
        raise FrameValidationError("; ".join(problems))


def dataset_report(frames: list, config=None) -> dict:
    """Summarise label balance and coverage across a list of frames."""
    n = len(frames)
    class_pixels = {name: 0 for name in CLASSES}
    class_frames = {name: 0 for name in CLASSES}
    weather_counts: dict = {}
    lighting_counts: dict = {}
    depths = []
    for frame in frames:
        mask = frame["mask"]
        for class_id, name in enumerate(CLASSES):
            px = int(np.count_nonzero(mask == class_id))
            class_pixels[name] += px
            if class_id and px:
                class_frames[name] += 1
        scene = frame["scene"]
        weather_counts[scene["weather"]] = weather_counts.get(scene["weather"], 0) + 1
        lighting_counts[scene["lighting"]] = lighting_counts.get(scene["lighting"], 0) + 1
        depths.extend(o["depth_m"] for o in scene["objects"])
    total_px = sum(class_pixels.values()) or 1
    return {
        "n_frames": n,
        "class_pixel_share": {k: round(v / total_px, 4) for k, v in class_pixels.items()},
        "class_frame_coverage": {k: (v / n if n else 0.0) for k, v in class_frames.items()},
        "weather_counts": weather_counts,
        "lighting_counts": lighting_counts,
        "depth_m": {
            "min": min(depths) if depths else None,
            "max": max(depths) if depths else None,
            "mean": round(sum(depths) / len(depths), 2) if depths else None,
        },
    }


def check_drift(report: dict, reference_share: dict, tolerance: float = 0.05) -> list:
    """Compare label shares with a reference distribution.

    Returns one message per class whose share moved more than
    ``tolerance`` (absolute share points). Empty = no drift flagged.
    """
    problems = []
    for name, ref in reference_share.items():
        got = report["class_pixel_share"].get(name)
        if got is None:
            problems.append(f"class {name} missing from report")
        elif abs(got - ref) > tolerance:
            problems.append(
                f"class {name} share {got:.4f} drifted from reference {ref:.4f} "
                f"(tolerance {tolerance})"
            )
    return problems


def gate_dataset(frames: list, width: int, height: int, reference_share: dict | None = None) -> dict:
    """Full gate: validate every frame, then report distribution + drift.

    Returns ``{"report": ..., "invalid_frames": [...], "drift": [...]}``.
    ``invalid_frames`` lists (frame index, problems) for rejected frames.
    """
    invalid = []
    for i, frame in enumerate(frames):
        problems = validate_frame(frame, width, height)
        if problems:
            invalid.append((i, problems))
    report = dataset_report(frames)
    drift = check_drift(report, reference_share) if reference_share else []
    return {"report": report, "invalid_frames": invalid, "drift": drift}
