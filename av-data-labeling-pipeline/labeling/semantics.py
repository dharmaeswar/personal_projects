"""Scene semantics and long-tail edge-case mining (added Dec 10, 2026).

For the Uber AV Labs Machine Learning Engineer I - Semantics role: raw
frames plus boxes are not yet a useful dataset. This module derives
scene-level semantic tags from the labeled boxes (density, vulnerable
road users, adverse conditions, occlusion, small objects), scores each
frame for long-tail value (rare classes, low model confidence, dense or
adverse scenes), and mines a balanced edge-case slice so rare scenes are
not drowned out by common ones when a dataset is assembled.

All inputs are the synthetic Frame/Box records from records.py. Tags are
rule-derived from box geometry and scene labels -- no learned model, no
real driving data, and no claim about any real AV system.
"""
from collections import Counter

VULNERABLE = ("pedestrian", "cyclist")
ADVERSE_MARKERS = ("night", "rain", "fog", "snow")
SMALL_AREA = 60 * 60          # px^2: small / distant object proxy
OCCLUSION_IOU = 0.30          # cross-class overlap proxy for occlusion
DENSE_COUNT = 5               # boxes at/above which a scene is dense


def scene_tags(frame):
    """Derive semantic tags for one frame from its boxes and scene label."""
    tags = set()
    labels = [b.label for b in frame.boxes]
    if any(m in frame.scene for m in ADVERSE_MARKERS):
        tags.add("adverse-conditions")
    if "night" in frame.scene:
        tags.add("night")
    if "rain" in frame.scene:
        tags.add("rain")
    if len(frame.boxes) >= DENSE_COUNT:
        tags.add("dense-scene")
    if not frame.boxes:
        tags.add("empty-scene")
    if any(label in VULNERABLE for label in labels):
        tags.add("vulnerable-road-users")
    if len(set(labels)) >= 3:
        tags.add("mixed-agent-scene")
    if any(b.area() < SMALL_AREA for b in frame.boxes):
        tags.add("small-objects")
    if any(b.confidence < 0.70 for b in frame.boxes):
        tags.add("low-confidence-objects")
    for i, a in enumerate(frame.boxes):
        for b in frame.boxes[i + 1:]:
            if a.label != b.label and a.iou(b) >= OCCLUSION_IOU:
                tags.add("possible-occlusion")
    return sorted(tags)


def class_frequencies(frames):
    """Share of all boxes per class across a corpus (0.0-1.0)."""
    counts = Counter(b.label for f in frames for b in f.boxes)
    total = sum(counts.values())
    if not total:
        return {}
    return {label: counts[label] / total for label in sorted(counts)}


def edge_case_score(frame, frequencies):
    """Long-tail value of one frame, 0.0-1.0 (higher = rarer / harder).

    Combines rarity of the classes present, model uncertainty, scene
    density and adverse conditions. Weights are explicit so the mining
    tradeoff is inspectable, not a black box.
    """
    if not frame.boxes:
        return 0.50  # empty frames may hide a missed object: keep visible
    rarity = max(1.0 - frequencies.get(b.label, 0.0) for b in frame.boxes)
    uncertainty = 1.0 - frame.mean_confidence()
    density = min(len(frame.boxes) / 8.0, 1.0)
    adverse = 1.0 if any(m in frame.scene for m in ADVERSE_MARKERS) else 0.0
    score = 0.40 * rarity + 0.30 * uncertainty + 0.15 * density + 0.15 * adverse
    return round(min(score, 1.0), 4)


def mine_edge_cases(frames, k=20):
    """Top-k frames by edge-case score, each with its semantic tags."""
    frequencies = class_frequencies(frames)
    scored = [
        {"frame_id": f.frame_id, "scene": f.scene,
         "score": edge_case_score(f, frequencies), "tags": scene_tags(f)}
        for f in frames
    ]
    scored.sort(key=lambda r: (-r["score"], r["frame_id"]))
    return scored[:k]


def balanced_slice(frames, k=20):
    """Pick k frames round-robin across scenes, hardest first per scene.

    Prevents one common scene (e.g. urban-day) from filling a training
    slice while night/rain long-tail scenes are left out.
    """
    frequencies = class_frequencies(frames)
    by_scene = {}
    for f in frames:
        by_scene.setdefault(f.scene, []).append(f)
    for scene_frames in by_scene.values():
        scene_frames.sort(
            key=lambda f: (-edge_case_score(f, frequencies), f.frame_id))
    picked, scenes = [], sorted(by_scene)
    while len(picked) < k and any(by_scene[s] for s in scenes):
        for scene in scenes:
            if by_scene[scene] and len(picked) < k:
                picked.append(by_scene[scene].pop(0))
    return picked


def tag_summary(frames):
    """Count of frames carrying each semantic tag across a corpus."""
    counts = Counter(tag for f in frames for tag in scene_tags(f))
    return dict(sorted(counts.items()))
