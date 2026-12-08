"""Active-learning loop: pick the next frames worth labeling.

Frames the model is least sure about teach it the most. Uncertainty is the
mean box confidence on the frame (low = unsure); frames with no boxes at all
score 0.0 and rank first, since an empty prediction may mean a missed object.
"""
from .records import Frame


def uncertainty(frame):
    if not frame.boxes:
        return 1.0
    return 1.0 - frame.mean_confidence()


def select_batch(frames, k, already_labeled=None):
    """Return the k most uncertain frames, skipping already-labeled ids."""
    done = set(already_labeled or [])
    pool = [f for f in frames if f.frame_id not in done]
    ranked = sorted(pool, key=lambda f: (-uncertainty(f), f.frame_id))
    return ranked[:k]


def batch_stats(selected):
    if not selected:
        return {"frames": 0, "mean_uncertainty": 0.0, "scenes": {}}
    scenes = {}
    for f in selected:
        scenes[f.scene] = scenes.get(f.scene, 0) + 1
    return {
        "frames": len(selected),
        "mean_uncertainty": round(
            sum(uncertainty(f) for f in selected) / len(selected), 3),
        "scenes": scenes,
    }
