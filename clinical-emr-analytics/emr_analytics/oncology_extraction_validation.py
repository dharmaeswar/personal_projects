"""Validate AI-extracted oncology concepts from synthetic clinical notes.

Added Dec 19, 2026 for a Flatiron Health Applied AI Data Scientist
application: apply an existing AI system to unstructured medical notes,
then validate the AI-generated research dataset for fitness-for-use --
per-concept precision/recall/F1 against gold labels, subgroup performance
slices (bias check), de-identification scan, and a plain-words verdict.

Honest limits: notes and gold labels are synthetic and invented here.
The extractor is a deterministic rule-based stand-in for an internal or
off-the-shelf LLM system; no LLM, API, or real patient data is used.
A real model plugs into the same extract -> validate interface.
"""
from __future__ import annotations

import re
from collections import defaultdict

CONCEPTS = ("diagnosis", "stage", "biomarker", "treatment", "progression")

# Synthetic notes: (note_id, subgroup, text, gold concepts present)
NOTES = [
    ("N01", "site_a", "Assessment: metastatic non-small cell lung cancer, stage IV. EGFR mutation positive. Started osimertinib. No progression on scan.",
     {"diagnosis": "NSCLC", "stage": "IV", "biomarker": "EGFR+", "treatment": "osimertinib"}),
    ("N02", "site_a", "Breast cancer, stage II. HER2 negative. Receiving adjuvant chemotherapy. Disease stable.",
     {"diagnosis": "breast", "stage": "II", "biomarker": "HER2-", "treatment": "chemotherapy"}),
    ("N03", "site_b", "Colon adenocarcinoma stage III, KRAS wild type. Plan FOLFOX. Imaging shows progression of liver lesions.",
     {"diagnosis": "colon", "stage": "III", "biomarker": "KRASwt", "treatment": "FOLFOX", "progression": "yes"}),
    ("N04", "site_b", "Prostate cancer, stage I, PSA monitored. Active surveillance, no treatment started.",
     {"diagnosis": "prostate", "stage": "I"}),
    ("N05", "site_a", "Melanoma stage III, BRAF V600E positive. Pembrolizumab planned. Prior scan showed progression.",
     {"diagnosis": "melanoma", "stage": "III", "biomarker": "BRAF+", "treatment": "pembrolizumab", "progression": "yes"}),
    ("N06", "site_b", "Pancreatic cancer stage IV. CA19-9 elevated. Gemcitabine started; progression noted at follow-up.",
     {"diagnosis": "pancreatic", "stage": "IV", "treatment": "gemcitabine", "progression": "yes"}),
    ("N07", "site_a", "Ovarian cancer stage II, BRCA1 positive. Carboplatin given. No evidence of progression.",
     {"diagnosis": "ovarian", "stage": "II", "biomarker": "BRCA1+", "treatment": "carboplatin"}),
    ("N09", "site_b", "HCC, stage four, on sorafenib; AFP rising, likely progressing.",
     {"diagnosis": "HCC", "stage": "IV", "treatment": "sorafenib", "progression": "yes"}),
    ("N08", "site_b", "Bladder cancer, stage II. PD-L1 high. Atezolizumab considered but not started.",
     {"diagnosis": "bladder", "stage": "II", "biomarker": "PD-L1high"}),
]

_PATTERNS = {
    "diagnosis": [(r"non-small cell lung|NSCLC", "NSCLC"), (r"breast cancer", "breast"),
                  (r"colon adenocarcinoma", "colon"), (r"prostate cancer", "prostate"),
                  (r"melanoma", "melanoma"), (r"pancreatic cancer", "pancreatic"),
                  (r"ovarian cancer", "ovarian"), (r"bladder cancer", "bladder")],
    "stage": [(r"stage (IV|III|II|I)\b", None)],
    "biomarker": [(r"EGFR mutation positive", "EGFR+"), (r"HER2 negative", "HER2-"),
                  (r"KRAS wild type", "KRASwt"), (r"BRAF V600E positive", "BRAF+"),
                  (r"BRCA1 positive", "BRCA1+"), (r"PD-L1 high", "PD-L1high")],
    "treatment": [(r"osimertinib", "osimertinib"), (r"chemotherapy", "chemotherapy"),
                  (r"FOLFOX", "FOLFOX"), (r"pembrolizumab", "pembrolizumab"),
                  (r"gemcitabine", "gemcitabine"), (r"carboplatin", "carboplatin")],
    "progression": [(r"(?<!no )(?<!No evidence of )progression", "yes")],
}
_NEGATED_TREATMENT = re.compile(r"(considered but not started|no treatment started)", re.I)
_PII = [re.compile(p) for p in (r"\b\d{3}-\d{2}-\d{4}\b", r"[\w.]+@[\w.]+\.\w+",
                                r"\bMRN[: ]*\d+\b", r"\bDOB[: ]?\d")]


def extract_concepts(text: str) -> dict:
    """Deterministic stand-in for an AI extraction system."""
    out = {}
    for concept, pats in _PATTERNS.items():
        for pat, value in pats:
            m = re.search(pat, text, re.I)
            if m:
                out[concept] = value if value is not None else m.group(1).upper()
                break
    if "progression" in out and re.search(r"no (evidence of )?progression", text, re.I):
        del out["progression"]
    if _NEGATED_TREATMENT.search(text):
        out.pop("treatment", None)
    return out


def validate_dataset(notes=NOTES, extractor=extract_concepts) -> dict:
    """Per-concept and overall precision/recall/F1 vs gold labels."""
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    errors = []
    for note_id, _sub, text, gold in notes:
        pred = extractor(text)
        for concept in CONCEPTS:
            g, p = gold.get(concept), pred.get(concept)
            if g is not None and p == g:
                tp[concept] += 1
            elif g is not None and p is not None:
                fp[concept] += 1; fn[concept] += 1
                errors.append((note_id, concept, g, p))
            elif g is not None:
                fn[concept] += 1; errors.append((note_id, concept, g, None))
            elif p is not None:
                fp[concept] += 1; errors.append((note_id, concept, None, p))
    per = {}
    for c in CONCEPTS:
        prec = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 1.0
        rec = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 1.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per[c] = {"tp": tp[c], "fp": fp[c], "fn": fn[c],
                  "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}
    t, f, n = sum(tp.values()), sum(fp.values()), sum(fn.values())
    prec = t / (t + f) if t + f else 1.0
    rec = t / (t + n) if t + n else 1.0
    overall = {"precision": round(prec, 4), "recall": round(rec, 4),
               "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0}
    return {"per_concept": per, "overall": overall, "errors": errors, "n_notes": len(notes)}


def subgroup_performance(notes=NOTES, extractor=extract_concepts) -> dict:
    """Recall by subgroup -- a first-pass bias / health-equity slice."""
    groups = defaultdict(list)
    for note in notes:
        groups[note[1]].append(note)
    out = {}
    for name, rows in sorted(groups.items()):
        out[name] = validate_dataset(rows, extractor)["overall"]
    recalls = [v["recall"] for v in out.values()]
    out["_recall_gap"] = round(max(recalls) - min(recalls), 4) if recalls else 0.0
    return out


def deidentification_scan(notes=NOTES) -> list:
    """Flag identifier-shaped strings; research datasets must be de-identified."""
    hits = []
    for note_id, _sub, text, _gold in notes:
        for pat in _PII:
            if pat.search(text):
                hits.append((note_id, pat.pattern))
    return hits


def fitness_verdict(report: dict, min_f1: float = 0.80, max_recall_gap: float = 0.20) -> dict:
    """Plain-words fitness-for-use verdict for clinical stakeholders."""
    weak = [c for c, m in report["per_concept"].items() if m["f1"] < min_f1]
    gap = subgroup_performance()["_recall_gap"]
    fit = not weak and gap <= max_recall_gap and not deidentification_scan()
    reasons = []
    if weak:
        reasons.append(f"concepts below F1 {min_f1}: {', '.join(weak)}")
    if gap > max_recall_gap:
        reasons.append(f"subgroup recall gap {gap} exceeds {max_recall_gap}")
    if deidentification_scan():
        reasons.append("identifier-shaped strings found; not de-identified")
    return {"fit_for_research_use": fit, "weak_concepts": weak,
            "subgroup_recall_gap": gap,
            "summary": "Fit for research use." if fit else "Not yet fit: " + "; ".join(reasons)}
