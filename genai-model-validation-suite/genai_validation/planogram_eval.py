"""Planogram-generation evaluation for GenAI merchandising systems.

Extends the suite to the generation half of a retail GenAI system: an
LLM that drafts planograms (which products go on a shelf, in what order,
with how many facings) for a merchandising team. This is the pattern a
Space, Presentation & Transitions team follows — deterministic business
rules (shelf capacity, facing limits, brand adjacency, category blocks)
checked against an LLM-drafted proposal, with a human in the loop before
anything reaches a store.

All assortments, SKUs and proposals are synthetic and seeded. No real
retailer, brand or product data is used. The candidate generator is a
deterministic rule-based policy with seeded faults, so every run is
reproducible offline. A model-backed generator plugs into the same
``generate()`` interface.

What it validates:
- Groundedness: every SKU in the proposal must exist in the assortment
  master. An invented SKU is a hallucination.
- Shelf capacity: facings x unit width must fit the shelf width.
- Facing limits: every placed SKU within its min/max facings.
- Brand adjacency: competing brands flagged as conflicting must not
  sit side by side.
- Category coverage: every required category must be represented.
- Confidence / human-in-the-loop: proposals below the confidence line
  go to a review queue instead of straight to execution.
- Verdict: PASS (clean), REVIEW (soft violation or low confidence —
  human review), FAIL (hard violation).
"""
from __future__ import annotations

# Synthetic assortment: 12 SKUs across 3 categories. Widths in inches
# per facing; min/max facings are the merchandising rules for the shelf.
ASSORTMENT = [
    {"sku": "CER-101", "name": "Honey Oats Cereal", "category": "Cereal",
     "brand": "Sunrise", "width_in": 3.0, "min_facings": 1, "max_facings": 3},
    {"sku": "CER-102", "name": "Bran Flakes", "category": "Cereal",
     "brand": "Sunrise", "width_in": 3.0, "min_facings": 1, "max_facings": 2},
    {"sku": "CER-103", "name": "Choco Puffs", "category": "Cereal",
     "brand": "ChocoCo", "width_in": 2.5, "min_facings": 1, "max_facings": 3},
    {"sku": "CER-104", "name": "Granola Mix", "category": "Cereal",
     "brand": "Harvest", "width_in": 2.5, "min_facings": 1, "max_facings": 2},
    {"sku": "SNK-201", "name": "Salted Crackers", "category": "Snacks",
     "brand": "CrispCo", "width_in": 2.0, "min_facings": 1, "max_facings": 3},
    {"sku": "SNK-202", "name": "Pretzel Sticks", "category": "Snacks",
     "brand": "CrispCo", "width_in": 2.0, "min_facings": 1, "max_facings": 2},
    {"sku": "SNK-203", "name": "Trail Mix Bar", "category": "Snacks",
     "brand": "Harvest", "width_in": 2.0, "min_facings": 1, "max_facings": 3},
    {"sku": "SNK-204", "name": "Rice Crisps", "category": "Snacks",
     "brand": "Puffed", "width_in": 2.0, "min_facings": 1, "max_facings": 2},
    {"sku": "BEV-301", "name": "Sparkling Water", "category": "Beverages",
     "brand": "AquaPure", "width_in": 3.0, "min_facings": 1, "max_facings": 3},
    {"sku": "BEV-302", "name": "Cold Brew Coffee", "category": "Beverages",
     "brand": "BeanCo", "width_in": 3.0, "min_facings": 1, "max_facings": 2},
    {"sku": "BEV-303", "name": "Orange Juice", "category": "Beverages",
     "brand": "CitrusCo", "width_in": 3.0, "min_facings": 1, "max_facings": 3},
    {"sku": "BEV-304", "name": "Iced Tea", "category": "Beverages",
     "brand": "BeanCo", "width_in": 2.5, "min_facings": 1, "max_facings": 2},
]

SHELF_WIDTH_IN = 48.0
REQUIRED_CATEGORIES = ["Cereal", "Snacks", "Beverages"]
# Brand pairs that must not sit adjacent on the shelf (direct competitors).
ADJACENCY_CONFLICTS = {frozenset(("Sunrise", "ChocoCo"))}
CONFIDENCE_FLOOR = 0.70

BY_SKU = {item["sku"]: item for item in ASSORTMENT}


def shelf_usage(proposal: list[dict]) -> float:
    """Total shelf inches a proposal consumes (unknown SKUs count 0)."""
    total = 0.0
    for placement in proposal:
        item = BY_SKU.get(placement["sku"])
        if item is not None:
            total += item["width_in"] * placement["facings"]
    return round(total, 2)


def evaluate_proposal(proposal: list[dict], confidence: float) -> dict:
    """Validate one LLM-drafted planogram against deterministic rules.

    Returns per-check results, findings, a verdict (PASS / REVIEW /
    FAIL) and whether the proposal belongs in the human-review queue.
    Hard violations (invented SKU, capacity breach, facing out of
    range) fail the proposal outright. Soft violations (brand adjacency,
    missing category, low confidence) send it to human review.
    """
    findings = []
    invented = [p["sku"] for p in proposal if p["sku"] not in BY_SKU]
    if invented:
        findings.append({"check": "groundedness", "severity": "High",
                         "detail": f"Invented SKUs not in assortment: {invented}"})
    usage = shelf_usage(proposal)
    over = usage > SHELF_WIDTH_IN
    if over:
        findings.append({"check": "capacity", "severity": "High",
                         "detail": f"Shelf usage {usage}in exceeds "
                                   f"{SHELF_WIDTH_IN}in by {round(usage - SHELF_WIDTH_IN, 2)}in"})
    facing_bad = []
    for p in proposal:
        item = BY_SKU.get(p["sku"])
        if item is None:
            continue
        if p["facings"] < item["min_facings"] or p["facings"] > item["max_facings"]:
            facing_bad.append(p["sku"])
    if facing_bad:
        findings.append({"check": "facings", "severity": "High",
                         "detail": f"Facings outside min/max: {facing_bad}"})
    adjacency_bad = []
    for left, right in zip(proposal, proposal[1:]):
        l_item, r_item = BY_SKU.get(left["sku"]), BY_SKU.get(right["sku"])
        if l_item is None or r_item is None:
            continue
        if frozenset((l_item["brand"], r_item["brand"])) in ADJACENCY_CONFLICTS:
            adjacency_bad.append((left["sku"], right["sku"]))
    if adjacency_bad:
        findings.append({"check": "adjacency", "severity": "Medium",
                         "detail": f"Conflicting brands adjacent: {adjacency_bad}"})
    present = {BY_SKU[p["sku"]]["category"] for p in proposal if p["sku"] in BY_SKU}
    missing = [c for c in REQUIRED_CATEGORIES if c not in present]
    if missing:
        findings.append({"check": "category_coverage", "severity": "Medium",
                         "detail": f"Required categories missing: {missing}"})
    low_confidence = confidence < CONFIDENCE_FLOOR
    if low_confidence:
        findings.append({"check": "confidence", "severity": "Medium",
                         "detail": f"Confidence {confidence} below floor {CONFIDENCE_FLOOR}"})
    hard = any(f["severity"] == "High" for f in findings)
    verdict = "FAIL" if hard else ("REVIEW" if findings else "PASS")
    return {"shelf_usage_in": usage, "shelf_width_in": SHELF_WIDTH_IN,
            "invented_skus": invented, "capacity_breach": over,
            "facing_violations": facing_bad,
            "adjacency_violations": adjacency_bad,
            "missing_categories": missing,
            "low_confidence": low_confidence, "findings": findings,
            "verdict": verdict, "human_review": verdict in ("REVIEW", "FAIL")}


class PlanogramCandidate:
    """LLM-style planogram generator: proposal plus self-confidence.

    ``seed`` selects the sampling run. Seed 0 is clean; higher seeds
    inject the faults a validator must catch: an invented SKU (seed 1),
    a shelf-capacity breach (seed 2), facings below the minimum
    (seed 3), conflicting brands placed adjacent (seed 4), and a clean
    layout the model itself is unsure about (seed 5, low confidence —
    the human-in-the-loop case).
    """

    name = "planogram-genai-v1"

    def generate(self, seed: int = 0) -> dict:
        placements = [
            {"sku": "CER-101", "facings": 2},
            {"sku": "CER-104", "facings": 1},
            {"sku": "CER-103", "facings": 2},
            {"sku": "SNK-201", "facings": 2},
            {"sku": "SNK-203", "facings": 2},
            {"sku": "SNK-204", "facings": 1},
            {"sku": "BEV-301", "facings": 2},
            {"sku": "BEV-303", "facings": 2},
        ]
        confidence = 0.92
        if seed == 1:
            placements = placements + [{"sku": "SKU-999", "facings": 1}]
            confidence = 0.88
        elif seed == 2:
            # Every SKU at its max facings: no facing violation, but the
            # shelf is over capacity — the capacity fault in isolation.
            placements = [
                {**p, "facings": BY_SKU[p["sku"]]["max_facings"]}
                for p in placements
            ]
            confidence = 0.90
        elif seed == 3:
            placements = [{**p, "facings": 0} if p["sku"] == "CER-101" else p
                          for p in placements]
            confidence = 0.85
        elif seed == 4:
            # Sunrise CER-102 placed next to ChocoCo CER-103: conflict.
            placements = [
                {"sku": "CER-102", "facings": 1},
                {"sku": "CER-103", "facings": 2},
                {"sku": "CER-104", "facings": 1},
                {"sku": "SNK-201", "facings": 2},
                {"sku": "SNK-203", "facings": 2},
                {"sku": "SNK-204", "facings": 1},
                {"sku": "BEV-301", "facings": 2},
                {"sku": "BEV-303", "facings": 2},
            ]
            confidence = 0.87
        elif seed == 5:
            confidence = 0.45
        return {"proposal": placements, "confidence": confidence}


def run_planogram_eval(candidate: PlanogramCandidate | None = None,
                       seeds: tuple[int, ...] = (0, 1, 2, 3, 4, 5)) -> dict:
    """Evaluate the candidate across seeds; aggregate pass/review/fail."""
    candidate = candidate or PlanogramCandidate()
    results = []
    for seed in seeds:
        draft = candidate.generate(seed=seed)
        result = evaluate_proposal(draft["proposal"], draft["confidence"])
        result["seed"] = seed
        results.append(result)
    verdicts = [r["verdict"] for r in results]
    return {"candidate": candidate.name, "proposals": len(results),
            "passed": verdicts.count("PASS"),
            "review": verdicts.count("REVIEW"),
            "failed": verdicts.count("FAIL"),
            "hallucination_rate": round(
                sum(1 for r in results if r["invented_skus"]) / len(results), 4),
            "capacity_breach_rate": round(
                sum(1 for r in results if r["capacity_breach"]) / len(results), 4),
            "human_review_queue": sum(1 for r in results if r["human_review"]),
            "results": results}
