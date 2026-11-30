"""Orchestration: run the full document pipeline end to end.

ingest -> layout detection -> field extraction -> retrieval indexing,
with evaluation against ground truth and a versioned registry entry for
the run. Pages that fail a stage are quarantined with the named reason
instead of being silently dropped, and the batch report counts them.
"""

from __future__ import annotations

import time

from . import evaluation, extraction, layout
from .retrieval import TfIdfIndex

# A document whose mean field confidence falls below this goes to review
# instead of being trusted outright.
REVIEW_THRESHOLD = 0.80


class ProcessedDocument:
    def __init__(self, document, fields, tables, scores, layout_acc,
                 mean_confidence):
        self.document = document
        self.fields = fields
        self.tables = tables
        self.scores = scores
        self.layout_acc = layout_acc
        self.mean_confidence = mean_confidence

    def to_dict(self):
        return {"doc_id": self.document.doc_id,
                "doc_type": self.document.doc_type,
                "title": self.document.title,
                "pages": self.document.page_count(),
                "fields": {k: f.to_dict() for k, f in self.fields.items()},
                "tables": self.tables,
                "scores": self.scores,
                "layout_accuracy": round(self.layout_acc, 3),
                "mean_confidence": round(self.mean_confidence, 3)}


def process_document(document):
    """Run one document through layout -> extraction -> evaluation."""
    detections = []
    layout_accs = []
    for page in document.pages:
        det = layout.detect_blocks(page)
        detections.extend(det)
        layout_accs.append(layout.layout_accuracy(page, det))
    fields = extraction.extract_fields(document)
    tables = extraction.extract_tables(document)
    scores = evaluation.extraction_scores(fields, document.ground_truth)
    mean_conf = extraction.mean_confidence(fields)
    layout_acc = (sum(layout_accs) / len(layout_accs)) if layout_accs else 0.0
    return ProcessedDocument(document, fields, tables, scores,
                             layout_acc, mean_conf)


def run_batch(documents, version="v1", config=None):
    """Process a batch; returns (results, quarantined, index, report)."""
    started = time.time()
    results = []
    quarantined = []
    for doc in documents:
        try:
            processed = process_document(doc)
        except Exception as exc:  # noqa: BLE001 - quarantine, don't crash batch
            quarantined.append({"doc_id": doc.doc_id, "reason": str(exc)})
            continue
        if processed.mean_confidence < REVIEW_THRESHOLD:
            quarantined.append({
                "doc_id": doc.doc_id,
                "reason": f"mean field confidence "
                          f"{processed.mean_confidence:.2f} below "
                          f"{REVIEW_THRESHOLD}"})
        results.append(processed)
    index = TfIdfIndex()
    index.build([(p.document.doc_id, p.document.all_text())
                 for p in results])
    scores = [p.scores for p in results]
    report = {
        "version": version,
        "config": config or {},
        "documents": len(results),
        "quarantined": len(quarantined),
        "pages": sum(p.document.page_count() for p in results),
        "extraction": evaluation.aggregate(scores),
        "mean_layout_accuracy": round(
            sum(p.layout_acc for p in results) / len(results), 3)
        if results else 0.0,
        "elapsed_seconds": round(time.time() - started, 3),
    }
    if report["elapsed_seconds"] > 0 and report["pages"] > 0:
        report["pages_per_second"] = round(
            report["pages"] / report["elapsed_seconds"], 1)
    return results, quarantined, index, report
