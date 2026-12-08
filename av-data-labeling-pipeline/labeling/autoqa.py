"""Auto-QA checks on labeled frames.

Every frame that leaves the pipeline must pass:
  - box-valid: every box inside the frame, at least 10x10 px, known class.
  - no-duplicates: no two boxes of the same class overlap with IoU >= 0.8.
  - coverage: every frame carries at least one box (an empty frame is a
    possible missed object, so it is flagged, not silently shipped).
  - agreement: when two labelers annotated the same frame, their boxes must
    match (same class, IoU >= 0.5) or the frame goes to adjudication.
A frame passes only when every applicable check passes.
"""
from .records import CLASSES, FRAME_W, FRAME_H

MIN_SIZE = 10
DUP_IOU = 0.8
MATCH_IOU = 0.5


def check_box_valid(frame):
    problems = []
    for b in frame.boxes:
        if b.label not in CLASSES:
            problems.append("unknown class %r" % b.label)
        if b.w < MIN_SIZE or b.h < MIN_SIZE:
            problems.append("box too small (%dx%d)" % (b.w, b.h))
        if b.x < 0 or b.y < 0 or b.x + b.w > FRAME_W or b.y + b.h > FRAME_H:
            problems.append("box outside frame")
    return problems


def check_no_duplicates(frame):
    problems = []
    boxes = frame.boxes
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i].label == boxes[j].label and boxes[i].iou(boxes[j]) >= DUP_IOU:
                problems.append("duplicate %s boxes (IoU %.2f)"
                                % (boxes[i].label, boxes[i].iou(boxes[j])))
    return problems


def check_coverage(frame):
    return [] if frame.boxes else ["frame has no labels"]


def check_agreement(frame_a, frame_b):
    """Compare two labelings of the same frame; return unmatched boxes."""
    unmatched = []
    used = set()
    for a in frame_a.boxes:
        best, best_iou = None, 0.0
        for j, b in enumerate(frame_b.boxes):
            if j in used or b.label != a.label:
                continue
            iou = a.iou(b)
            if iou > best_iou:
                best, best_iou = j, iou
        if best is None or best_iou < MATCH_IOU:
            unmatched.append("no match for %s box at (%d,%d)" % (a.label, a.x, a.y))
        else:
            used.add(best)
    for j, b in enumerate(frame_b.boxes):
        if j not in used:
            unmatched.append("extra %s box at (%d,%d)" % (b.label, b.x, b.y))
    return unmatched


def qa_frame(frame, second_labeling=None):
    problems = check_box_valid(frame) + check_no_duplicates(frame) \
        + check_coverage(frame)
    if second_labeling is not None:
        problems += check_agreement(frame, second_labeling)
    return {"frame_id": frame.frame_id, "passed": not problems,
            "problems": problems}


def qa_batch(frames, second_labelings=None):
    second_labelings = second_labelings or {}
    results = [qa_frame(f, second_labelings.get(f.frame_id)) for f in frames]
    passed = sum(1 for r in results if r["passed"])
    return {"frames": len(results), "passed": passed,
            "failed": len(results) - passed,
            "pass_rate": round(passed / len(results), 3) if results else 0.0,
            "results": results}
