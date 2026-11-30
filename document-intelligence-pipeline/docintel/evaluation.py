"""Evaluation: score extraction and retrieval against ground truth.

Field extraction is scored per document as precision / recall / F1 over
the seeded ground-truth fields (a field counts as correct only when its
value matches exactly). Retrieval is scored as precision@k against the
documents whose text contains the query's key terms. The report names
every miss, so a regression shows up as a named field, not a number.
"""

from __future__ import annotations


def extraction_scores(extracted, ground_truth):
    """extracted: {name: Field}; ground_truth: {name: value}."""
    pred = {k: f.value for k, f in extracted.items()}
    truth = ground_truth
    correct = sum(1 for k, v in pred.items() if truth.get(k) == v)
    wrong = [k for k, v in pred.items()
             if k in truth and truth[k] != v]
    missing = [k for k in truth if k not in pred]
    extra = [k for k in pred if k not in truth]
    precision = correct / len(pred) if pred else 0.0
    recall = correct / len(truth) if truth else 0.0
    f1 = (2 * precision * recall / (precision + recall)
          if precision + recall > 0 else 0.0)
    return {"precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(f1, 3), "correct": correct,
            "wrong": wrong, "missing": missing, "extra": extra}


def retrieval_precision_at_k(results, relevant_ids, k=3):
    """results: [(doc_id, score)] ranked; relevant_ids: set of doc ids."""
    top = [d for d, _ in results[:k]]
    if not top:
        return 0.0
    hits = sum(1 for d in top if d in relevant_ids)
    return round(hits / len(top), 3)


def aggregate(scores):
    """Mean precision/recall/F1 across per-document score dicts."""
    if not scores:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0, "documents": 0}
    n = len(scores)
    return {"precision": round(sum(s["precision"] for s in scores) / n, 3),
            "recall": round(sum(s["recall"] for s in scores) / n, 3),
            "f1": round(sum(s["f1"] for s in scores) / n, 3),
            "documents": n}
