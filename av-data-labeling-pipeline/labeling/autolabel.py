"""Model pre-labeling and autolabel routing.

The model proposes boxes with a confidence per box. The router decides what
happens to each frame:
  - auto-accept: every box is high confidence -> labels ship as-is.
  - human review: some boxes are mid confidence -> a labeler checks them.
  - human label: boxes are low confidence (or the frame has none) -> a
    labeler labels the frame from scratch.
Thresholds are explicit inputs so the tradeoff is measurable, not hidden.
"""
from .records import Frame

DEFAULT_ACCEPT = 0.90
DEFAULT_REVIEW = 0.70


def route_frame(frame, accept=DEFAULT_ACCEPT, review=DEFAULT_REVIEW):
    """Return (route, counts) for one frame."""
    if not frame.boxes:
        return "human-label", {"auto": 0, "review": 0, "label": 0}
    confs = [b.confidence for b in frame.boxes]
    if min(confs) >= accept:
        return "auto-accept", {"auto": len(confs), "review": 0, "label": 0}
    if min(confs) >= review:
        n_review = sum(1 for c in confs if c < accept)
        return "human-review", {"auto": len(confs) - n_review,
                                "review": n_review, "label": 0}
    return "human-label", {"auto": 0, "review": 0, "label": len(confs)}


def route_batch(frames, accept=DEFAULT_ACCEPT, review=DEFAULT_REVIEW):
    """Route a batch; returns per-route frame counts and box counts."""
    routes = {"auto-accept": 0, "human-review": 0, "human-label": 0}
    boxes = {"auto": 0, "review": 0, "label": 0}
    for f in frames:
        route, counts = route_frame(f, accept, review)
        routes[route] += 1
        for k in boxes:
            boxes[k] += counts[k]
    total = sum(routes.values()) or 1
    return {
        "routes": routes,
        "boxes": boxes,
        "auto_accept_rate": routes["auto-accept"] / total,
        "human_share": (routes["human-review"] + routes["human-label"]) / total,
    }
