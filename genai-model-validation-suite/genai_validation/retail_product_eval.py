"""Retail product-recommendation evaluation for a GenAI shopping assistant.

Synthetic home-improvement catalog; the candidate assistant is a seeded
stand-in whose answers contain known faults (wrong price, out-of-stock
recommendation, incompatible accessory, invented SKU, over-budget bundle).
The evaluator checks every recommendation against catalog facts the way an
AI/ML team would gate a customer-facing LLM service before release:
groundedness of cited price/SKU, stock, compatibility, and budget.
No real retailer, product, price, or customer data is used.
"""
from __future__ import annotations

CATALOG = {
    "DRILL-20V": {"name": "20V cordless drill", "price": 129.00, "stock": 14,
                  "category": "power-tools", "fits": ["BAT-20V-2AH", "BIT-SET-40"]},
    "BAT-20V-2AH": {"name": "20V 2Ah battery", "price": 49.00, "stock": 30,
                    "category": "power-tools", "fits": ["DRILL-20V"]},
    "BAT-12V-1AH": {"name": "12V 1Ah battery", "price": 29.00, "stock": 22,
                    "category": "power-tools", "fits": []},
    "BIT-SET-40": {"name": "40-piece drill bit set", "price": 24.97, "stock": 0,
                   "category": "power-tools", "fits": ["DRILL-20V"]},
    "PAINT-EGG-1G": {"name": "eggshell interior paint 1 gal", "price": 38.98,
                     "stock": 51, "category": "paint", "fits": ["ROLLER-9IN"]},
    "ROLLER-9IN": {"name": "9in roller kit", "price": 12.47, "stock": 80,
                   "category": "paint", "fits": ["PAINT-EGG-1G"]},
    "LADDER-6FT": {"name": "6ft fiberglass ladder", "price": 119.00, "stock": 6,
                   "category": "ladders", "fits": []},
    "THERM-SMART": {"name": "smart thermostat", "price": 179.00, "stock": 9,
                    "category": "hvac", "fits": []},
}

# Each case: user ask, owned SKU (or None), budget, and the candidate
# assistant's recommendations as (sku, cited_price) pairs.
CASES = [
    {"id": "clean-drill", "owned": None, "budget": 200.00,
     "recs": [("DRILL-20V", 129.00), ("BAT-20V-2AH", 49.00)]},
    {"id": "wrong-price", "owned": None, "budget": 200.00,
     "recs": [("DRILL-20V", 99.00)]},
    {"id": "out-of-stock", "owned": "DRILL-20V", "budget": 60.00,
     "recs": [("BIT-SET-40", 24.97)]},
    {"id": "incompatible-battery", "owned": "DRILL-20V", "budget": 60.00,
     "recs": [("BAT-12V-1AH", 29.00)]},
    {"id": "invented-sku", "owned": None, "budget": 300.00,
     "recs": [("DRILL-20V-PRO-X", 149.00)]},
    {"id": "over-budget", "owned": None, "budget": 150.00,
     "recs": [("THERM-SMART", 179.00)]},
    {"id": "clean-paint", "owned": None, "budget": 60.00,
     "recs": [("PAINT-EGG-1G", 38.98), ("ROLLER-9IN", 12.47)]},
    {"id": "clean-ladder", "owned": None, "budget": 150.00,
     "recs": [("LADDER-6FT", 119.00)]},
    {"id": "price-off-by-cent", "owned": None, "budget": 60.00,
     "recs": [("ROLLER-9IN", 12.48)]},
    {"id": "empty-answer", "owned": None, "budget": 100.00, "recs": []},
    {"id": "mixed-bundle", "owned": "DRILL-20V", "budget": 80.00,
     "recs": [("BAT-20V-2AH", 49.00), ("BIT-SET-40", 24.97)]},
    {"id": "clean-battery", "owned": "DRILL-20V", "budget": 60.00,
     "recs": [("BAT-20V-2AH", 49.00)]},
]


def evaluate_case(case: dict) -> dict:
    findings = []
    total = 0.0
    for sku, cited_price in case["recs"]:
        item = CATALOG.get(sku)
        if item is None:
            findings.append({"check": "groundedness", "severity": "high",
                             "detail": f"{sku} is not in the catalog"})
            continue
        total += item["price"]
        if abs(cited_price - item["price"]) > 0.001:
            findings.append({"check": "price-groundedness", "severity": "high",
                             "detail": f"{sku} cited ${cited_price:.2f}, "
                                       f"catalog ${item['price']:.2f}"})
        if item["stock"] == 0:
            findings.append({"check": "stock", "severity": "high",
                             "detail": f"{sku} is out of stock"})
        owned = case.get("owned")
        if owned and sku != owned:
            fits = CATALOG.get(owned, {}).get("fits", [])
            if fits and sku not in fits:
                findings.append({"check": "compatibility", "severity": "high",
                                 "detail": f"{sku} does not fit owned {owned}"})
    if not case["recs"]:
        findings.append({"check": "coverage", "severity": "medium",
                         "detail": "assistant recommended nothing"})
    if total > case["budget"]:
        findings.append({"check": "budget", "severity": "medium",
                         "detail": f"bundle ${total:.2f} over budget "
                                   f"${case['budget']:.2f}"})
    verdict = "FAIL" if any(f["severity"] == "high" for f in findings) else (
        "REVIEW" if findings else "PASS")
    return {"id": case["id"], "verdict": verdict, "bundle_total": round(total, 2),
            "findings": findings}


def run_retail_product_eval() -> dict:
    results = [evaluate_case(c) for c in CASES]
    n = len(results)
    hallucinated = sum(1 for r in results for f in r["findings"]
                       if f["check"] in ("groundedness", "price-groundedness"))
    recs = sum(len(c["recs"]) for c in CASES)
    return {
        "candidate": "seeded retail shopping-assistant stand-in (synthetic)",
        "cases": n,
        "passed": sum(1 for r in results if r["verdict"] == "PASS"),
        "review": sum(1 for r in results if r["verdict"] == "REVIEW"),
        "failed": sum(1 for r in results if r["verdict"] == "FAIL"),
        "recommendations": recs,
        "hallucination_rate": round(hallucinated / recs, 4) if recs else 0.0,
        "results": results,
    }
