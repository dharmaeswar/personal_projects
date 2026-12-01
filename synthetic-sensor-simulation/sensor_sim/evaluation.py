"""Evaluation: realism of the synthetic data and its downstream utility.

Two questions, answered separately, the way the Nuro role asks them:

1. Realism — does the synthetic lidar look like real sensor data?
   Point density per 10 m range band, and the range histogram compared
   against a seeded reference distribution (mean absolute difference
   between the normalised histograms).
2. Utility — is the synthetic data useful for a downstream task, not
   just pretty? A simple clustering detector runs on the synthetic
   lidar points (no ground-truth labels allowed in) and is scored
   against the true boxes with precision and recall.

The detector is deliberately simple: it is the downstream task being
measured, not a claim of a production perception stack.
"""

import math


def range_histogram(points, band_m=10.0, max_range=80.0):
    """Normalised histogram of point ranges over equal bands."""
    n_bands = int(max_range / band_m)
    counts = [0] * n_bands
    for p in points:
        idx = min(n_bands - 1, int(p["range_m"] / band_m))
        counts[idx] += 1
    total = sum(counts) or 1
    return [c / total for c in counts]


def reference_histogram(n_bands):
    """Seeded 'real sensor' reference: density falls with range.

    A fixed exponential decay, normalised. It stands in for a
    recorded reference scan; the README says so and the comparison
    is only as good as that stand-in.
    """
    raw = [math.exp(-0.45 * i) for i in range(n_bands)]
    total = sum(raw)
    return [r / total for r in raw]


def histogram_gap(points, band_m=10.0, max_range=80.0):
    """Mean absolute difference between synthetic and reference histograms."""
    synth = range_histogram(points, band_m, max_range)
    ref = reference_histogram(len(synth))
    return sum(abs(a - b) for a, b in zip(synth, ref)) / len(synth)


def point_density_by_band(points, band_m=10.0, max_range=80.0):
    """Raw point counts per 10 m range band."""
    n_bands = int(max_range / band_m)
    counts = [0] * n_bands
    for p in points:
        idx = min(n_bands - 1, int(p["range_m"] / band_m))
        counts[idx] += 1
    return counts


def _clusters(points, link_m=1.5):
    """Greedy single-linkage clustering on (x, y) of raised points."""
    raised = [p for p in points if p["z"] > 0.3]
    clusters, used = [], [False] * len(raised)
    for i, p in enumerate(raised):
        if used[i]:
            continue
        members, stack = [p], [i]
        used[i] = True
        while stack:
            j = stack.pop()
            for k, q in enumerate(raised):
                if used[k]:
                    continue
                dx = raised[j]["x"] - q["x"]
                dy = raised[j]["y"] - q["y"]
                if dx * dx + dy * dy <= link_m * link_m:
                    used[k] = True
                    members.append(q)
                    stack.append(k)
        if len(members) >= 3:
            clusters.append(members)
    return clusters


def detect_and_score(points, scene, expand_m=1.0):
    """Cluster detector on synthetic lidar, scored vs true boxes.

    A box counts as detected when a cluster of >= 3 points falls
    inside its footprint expanded by expand_m. Returns precision,
    recall, and the raw counts. The detector never sees obj_id.
    """
    clusters = _clusters(points)
    detected = set()
    matched_clusters = 0
    for members in clusters:
        hit = False
        for box in scene.boxes:
            lo, hi = box.min_corner, box.max_corner
            inside = any(lo[0] - expand_m <= p["x"] <= hi[0] + expand_m
                         and lo[1] - expand_m <= p["y"] <= hi[1] + expand_m
                         for p in members)
            if inside:
                detected.add(box.obj_id)
                hit = True
        if hit:
            matched_clusters += 1
    precision = matched_clusters / len(clusters) if clusters else 0.0
    recall = len(detected) / len(scene.boxes) if scene.boxes else 0.0
    return {
        "clusters": len(clusters),
        "matched_clusters": matched_clusters,
        "boxes_detected": len(detected),
        "boxes_total": len(scene.boxes),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
    }
