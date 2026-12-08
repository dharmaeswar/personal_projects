"""Records for the AV data-labeling pipeline.

A frame is one synthetic camera image from a driving scene. A label is one
bounding box on a frame. A task is the unit of work handed to a labeler or to
the autolabeler: one frame plus the labels already on it.
"""
from dataclasses import dataclass, field
import random

CLASSES = ("vehicle", "pedestrian", "cyclist", "traffic-light", "traffic-sign")
FRAME_W, FRAME_H = 1280, 720


@dataclass
class Box:
    """One bounding box: x/y are the top-left corner, w/h the size in pixels."""
    label: str
    x: int
    y: int
    w: int
    h: int
    confidence: float = 1.0
    source: str = "human"  # "human", "model", "autolabel"

    def area(self):
        return self.w * self.h

    def iou(self, other):
        """Intersection-over-union with another box, 0.0 when disjoint."""
        x0 = max(self.x, other.x)
        y0 = max(self.y, other.y)
        x1 = min(self.x + self.w, other.x + other.w)
        y1 = min(self.y + self.h, other.y + other.h)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        inter = (x1 - x0) * (y1 - y0)
        union = self.area() + other.area() - inter
        return inter / union if union else 0.0


@dataclass
class Frame:
    frame_id: str
    scene: str  # e.g. "urban-day", "highway-night", "suburban-rain"
    boxes: list = field(default_factory=list)

    def mean_confidence(self):
        if not self.boxes:
            return 0.0
        return sum(b.confidence for b in self.boxes) / len(self.boxes)


def make_frames(n, seed=7):
    """Generate n synthetic frames with seeded random boxes (no real data)."""
    rng = random.Random(seed)
    scenes = ["urban-day", "highway-day", "urban-night", "suburban-rain"]
    frames = []
    for i in range(n):
        scene = scenes[i % len(scenes)]
        boxes = []
        for _ in range(rng.randint(1, 6)):
            w = rng.randint(30, 320)
            h = rng.randint(30, 260)
            boxes.append(Box(
                label=rng.choice(CLASSES),
                x=rng.randint(0, FRAME_W - w),
                y=rng.randint(0, FRAME_H - h),
                w=w, h=h,
                confidence=round(rng.uniform(0.55, 0.99), 2),
                source="model",
            ))
        frames.append(Frame(frame_id="frame-%04d" % i, scene=scene, boxes=boxes))
    return frames
