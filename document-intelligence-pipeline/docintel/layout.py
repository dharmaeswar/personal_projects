"""Layout segmentation: turn a page of raw blocks into labeled regions.

This is the document-understanding equivalent of an object-detection
stage (the role ViT / DETR-style models play in a production system):
given the geometry and typography of each visual element, label it as a
title, heading, paragraph, table, figure caption or footer, with a
confidence score.

Honest limit: the detector here is a deterministic, rule-based stand-in
that reads the same features a learned detector would (bounding box,
font size, bold, position, text shape). A learned model plugs into the
same `detect_blocks` interface — it returns the same labeled boxes with
confidences — so the pipeline, evaluation and serving layers are
unchanged when the detector is swapped.
"""

from __future__ import annotations

from .documents import Block


class Detection:
    def __init__(self, block_id, label, confidence, bbox):
        self.block_id = block_id
        self.label = label
        self.confidence = confidence
        self.bbox = bbox

    def to_dict(self):
        return {"block_id": self.block_id, "label": self.label,
                "confidence": round(self.confidence, 3),
                "bbox": self.bbox}


def _classify(block, page_height=792, page_width=612):
    """Rule-based label + confidence from geometry and typography."""
    # Footers sit at the bottom of the page in small type, or carry the
    # "Page N —" running-footer text.
    if block.font_size <= 9 and (block.text.startswith("Page ")
                                 or block.y0 > page_height - 60):
        return "footer", 0.97
    # Titles are the largest, boldest text at the top of the first page.
    if block.font_size >= 18 and block.bold:
        return "title", 0.97
    # Headings are bold, mid-size, short.
    if block.bold and 12 <= block.font_size < 18 and len(block.text) <= 40:
        return "heading", 0.95
    # Captions start with "Figure" and are small.
    if block.text.startswith("Figure") and block.font_size <= 10:
        return "figure_caption", 0.96
    # Tables carry structured cell data.
    if block.table is not None:
        return "table", 0.98
    # Everything else that reads as body copy is a paragraph.
    if block.font_size <= 12:
        return "paragraph", 0.93
    return "paragraph", 0.70


def detect_blocks(page):
    """Label every block on a page. Returns a list of Detection."""
    detections = []
    for b in page.blocks:
        label, confidence = _classify(b)
        detections.append(Detection(b.block_id, label, confidence,
                                    [b.x0, b.y0, b.x1, b.y1]))
    return detections


def reading_order(detections, blocks):
    """Sort detections top-to-bottom, left-to-right (document reading order)."""
    by_id = {b.block_id: b for b in blocks}
    return sorted(detections,
                  key=lambda d: (by_id[d.block_id].y0, by_id[d.block_id].x0))


def layout_accuracy(page, detections):
    """Fraction of blocks whose predicted label matches the true label."""
    if not page.blocks:
        return 0.0
    pred = {d.block_id: d.label for d in detections}
    correct = sum(1 for b in page.blocks if pred.get(b.block_id) == b.block_type)
    return correct / len(page.blocks)
