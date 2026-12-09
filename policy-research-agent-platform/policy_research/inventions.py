"""Invention harvester: score and rank invention disclosures for patenting.

Each disclosure carries novelty signals, a claim count, product fit, and
a prior-art overlap estimate. The score is a transparent weighted sum,
so any ranking can be explained from its inputs. Nothing here is legal
advice and no real invention is described — all disclosures are invented.
"""

PRODUCTS = ("Comet", "Computer", "Search")

# Weights sum to 1.0.
WEIGHTS = {"novelty": 0.40, "claims": 0.25, "product_fit": 0.20, "prior_art": 0.15}

PATENT_THRESHOLD = 0.65


def score_disclosure(disclosure):
    """Score one disclosure in [0, 1]; returns the score and its parts."""
    novelty = min(1.0, len(disclosure.get("novelty_signals", [])) / 4.0)
    claims = min(1.0, disclosure.get("claim_count", 0) / 10.0)
    product_fit = 1.0 if disclosure.get("product") in PRODUCTS else 0.3
    prior_art = 1.0 - max(0.0, min(1.0, disclosure.get("prior_art_overlap", 0.0)))
    parts = {"novelty": novelty, "claims": claims,
             "product_fit": product_fit, "prior_art": prior_art}
    score = sum(WEIGHTS[k] * parts[k] for k in WEIGHTS)
    return round(score, 3), parts


def rank_disclosures(disclosures):
    """Score every disclosure and return them ranked best first."""
    ranked = []
    for d in disclosures:
        score, parts = score_disclosure(d)
        ranked.append({**d, "score": score, "score_parts": parts,
                       "patent_candidate": score >= PATENT_THRESHOLD})
    ranked.sort(key=lambda item: (-item["score"], item["disclosure_id"]))
    return ranked


def sample_disclosures():
    """Six invented disclosures spanning the product portfolio."""
    return [
        {"disclosure_id": "INV-001", "title": "Citation-grounded answer synthesis",
         "product": "Search", "claim_count": 12,
         "novelty_signals": ["source-grounded synthesis", "citation ranking",
                             "verbatim filter", "query rewriting"],
         "prior_art_overlap": 0.20,
         "notes": "Engineers: A. Rao, B. Chen. Filed from the search team."},
        {"disclosure_id": "INV-002", "title": "Agent identity disclosure badge",
         "product": "Computer", "claim_count": 6,
         "novelty_signals": ["on-behalf disclosure", "transaction tagging"],
         "prior_art_overlap": 0.45,
         "notes": "Covers agent acting in commerce; see POL-011."},
        {"disclosure_id": "INV-003", "title": "Privacy-preserving profiling opt-out sync",
         "product": "Comet", "claim_count": 9,
         "novelty_signals": ["cross-device opt-out", "deletion propagation",
                             "consent ledger"],
         "prior_art_overlap": 0.30,
         "notes": "Implements the 45-day profiling opt-out in POL-007."},
        {"disclosure_id": "INV-004", "title": "Incident reporting pipeline for frontier models",
         "product": "Search", "claim_count": 4,
         "novelty_signals": ["72-hour incident clock"],
         "prior_art_overlap": 0.60,
         "notes": "Tracks the POL-001 incident reporting duty."},
        {"disclosure_id": "INV-005", "title": "Verbatim-reproduction filter for training outputs",
         "product": "Search", "claim_count": 11,
         "novelty_signals": ["near-verbatim detection", "source-fact grounding",
                             "output filter", "opt-out registry lookup"],
         "prior_art_overlap": 0.15,
         "notes": "Implements the POL-005 filing commitments."},
        {"disclosure_id": "INV-006", "title": "Minor-safe chatbot guardrail profile",
         "product": "Comet", "claim_count": 8,
         "novelty_signals": ["minor-directed detection", "manipulation scoring",
                             "human contact surfacing"],
         "prior_art_overlap": 0.25,
         "notes": "Contact: j.park@example.com for the minors guidance work."},
    ]
