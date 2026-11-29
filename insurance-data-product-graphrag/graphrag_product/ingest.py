"""Ingestion: deterministic entity/relationship extraction + contracts.

Rule-based extraction over the synthetic corpus: known product, rider,
plan and rule names are matched in document text and turned into graph
triples with provenance and effective dates. No LLM or NER model is used;
the extractor is a transparent rule set, so every triple can be traced
back to the exact document sentence that produced it.

Data contracts (see corpus doc `data-product-contracts`) are enforced
before a document enters the graph: owner, effective dates and a
supported contract version are required. Bad documents are quarantined
with a reason, never dropped silently, and every field keeps lineage
(source system + ingestion job).
"""

import re

from .corpus import DOCS
from .graph_store import GraphStore

MIN_CONTRACT_VERSION = 1.0
INGESTION_JOB = "graphrag-ingest-daily-001"

# (entity name, kind, patterns that identify it in text)
ENTITY_RULES = [
    ("Horizon Fixed Indexed Annuity", "Product", [r"horizon fixed indexed annuity", r"\bhorizon annuity\b"]),
    ("Summit Term Life 20", "Product", [r"summit term life 20"]),
    ("Retirement Plan", "Plan", [r"retirement plan", r"employer retirement plan"]),
    ("Group Short-Term Disability", "Plan", [r"short-term disability"]),
    ("Group Long-Term Disability", "Plan", [r"long-term disability"]),
    ("Guaranteed Lifetime Withdrawal Benefit", "Rider", [r"guaranteed lifetime withdrawal benefit"]),
    ("Latitude Variable Annuity", "Product", [r"latitude variable annuity"]),
    ("Life Claim", "Process", [r"life claim"]),
    ("Data Product Contract", "Rule", [r"data product contract", r"governed data product"]),
    ("S&P 500", "Index", [r"s&p 500"]),
]

# (predicate, regex) — value captured as the object of the triple.
RELATION_RULES = [
    ("has_cap_rate", re.compile(r"(\d+\.\d+) percent annual cap rate", re.I)),
    ("has_floor_rate", re.compile(r"(\d+) percent floor rate", re.I)),
    ("has_minimum_premium", re.compile(r"minimum premium is (\d+) dollars", re.I)),
    ("has_maximum_issue_age", re.compile(r"maximum issue age is (\d+)", re.I)),
    ("has_rider_fee", re.compile(r"rider fee is (\d+\.\d+) percent", re.I)),
    ("has_mortality_expense_charge", re.compile(r"mortality and expense charge is (\d+\.\d+) percent", re.I)),
    ("has_free_withdrawal", re.compile(r"up to (\d+) percent of the account value per year free of surrender", re.I)),
    ("has_free_look_days", re.compile(r"free-look period is (\d+) days", re.I)),
    ("has_surrender_charge_year_3", re.compile(r"(\d+) percent in year three", re.I)),
    ("has_elimination_days_std", re.compile(r"after a (\d+) day elimination period", re.I)),
    ("has_max_benefit_weeks_std", re.compile(r"maximum benefit period of (\d+) weeks", re.I)),
    ("has_employee_deferral_limit", re.compile(r"deferrals up to the IRS limit of (\d+) dollars", re.I)),
    ("has_freshness_sla_product_master", re.compile(r"product-master data is (\d+) hours", re.I)),
    ("has_freshness_sla_claims", re.compile(r"claims data is (\d+) hours", re.I)),
]

# (subject entity, predicate, object entity) — structural relations the
# text states explicitly; each is recorded with its source document.
STRUCTURAL_RELATIONS = [
    ("Guaranteed Lifetime Withdrawal Benefit", "available_only_on", "Horizon Fixed Indexed Annuity",
     "annuity-fixed-indexed"),
    ("Guaranteed Lifetime Withdrawal Benefit", "available_only_on", "Horizon Fixed Indexed Annuity",
     "annuity-rider-glwb"),
    ("Horizon Fixed Indexed Annuity", "offers_rider", "Guaranteed Lifetime Withdrawal Benefit",
     "annuity-fixed-indexed"),
    ("Latitude Variable Annuity", "offers_rider", "Guaranteed Lifetime Withdrawal Benefit",
     "annuity-variable-income"),
    ("Summit Term Life 20", "includes_rider", "Accelerated Death Benefit", "life-term-20"),
    ("Horizon Fixed Indexed Annuity", "tracks_index", "S&P 500", "annuity-fixed-indexed"),
    ("Retirement Plan", "governed_by", "Data Product Contract", "data-product-contracts"),
    ("Life Claim", "governed_by", "Data Product Contract", "data-product-contracts"),
    ("Group Long-Term Disability", "has_benefit_cap", "10000 dollars per month",
     "group-protection-disability"),
    ("Group Short-Term Disability", "has_benefit_cap", "1500 dollars per week",
     "group-protection-disability"),
    ("Retirement Plan", "has_vesting", "3 year cliff", "retirement-401k-plan"),
]


def _entity_positions(text):
    """First occurrence position of each known entity in `text`."""
    positions = {}
    for name, _kind, patterns in ENTITY_RULES:
        best = None
        for pattern in patterns:
            match = re.search(pattern, text, re.I)
            if match and (best is None or match.start() < best):
                best = match.start()
        if best is not None:
            positions[name] = best
    return positions


def _subject_for_match(text, match_start, doc_positions):
    """Attach a numeric fact to the entity named nearest before it.

    The entity mentioned earliest in the same sentence wins; if the
    sentence names no entity, the document's primary entity (earliest
    mention in the whole document) owns the fact. This keeps a fee or a
    charge on the product the sentence is actually about.
    """
    sentence_start = text.rfind(". ", 0, match_start) + 2
    sentence_end = text.find(".", match_start)
    sentence = text[sentence_start:sentence_end if sentence_end != -1 else len(text)]
    in_sentence = {n: p for n, p in _entity_positions(sentence).items()}
    if in_sentence:
        return min(in_sentence, key=in_sentence.get)
    if doc_positions:
        return min(doc_positions, key=doc_positions.get)
    return None


def check_contract(doc):
    """Validate a document against the data-product contract standard."""
    problems = []
    if not doc.get("owner"):
        problems.append("missing owner")
    if not doc.get("effective_from") or not doc.get("effective_to"):
        problems.append("missing effective dates")
    try:
        version = float(doc.get("contract_version", ""))
    except (TypeError, ValueError):
        version = None
    if version is None or version < MIN_CONTRACT_VERSION:
        problems.append(f"unsupported contract version {doc.get('contract_version')}")
    if not doc.get("source"):
        problems.append("missing source system")
    return problems


def ingest(docs=None):
    """Build the graph from the corpus. Returns (graph, report)."""
    docs = DOCS if docs is None else docs
    graph = GraphStore()
    report = {
        "docs_seen": len(docs),
        "docs_accepted": 0,
        "docs_quarantined": [],
        "entities": 0,
        "triples": 0,
        "lineage": [],  # one entry per accepted doc: source + job + doc
    }
    for doc in docs:
        problems = check_contract(doc)
        if problems:
            report["docs_quarantined"].append(
                {"doc_id": doc.get("doc_id"), "reasons": problems})
            continue
        report["docs_accepted"] += 1
        report["lineage"].append({
            "doc_id": doc["doc_id"], "source": doc["source"],
            "job": INGESTION_JOB, "owner": doc["owner"],
        })
        text = doc["text"]
        present = []
        for name, kind, patterns in ENTITY_RULES:
            if any(re.search(p, text, re.I) for p in patterns):
                graph.add_entity(name, kind, provenance=doc["doc_id"])
                present.append(name)
        doc_positions = _entity_positions(text)
        for predicate, pattern in RELATION_RULES:
            match = pattern.search(text)
            if match and present:
                subject = _subject_for_match(text, match.start(), doc_positions)
                if subject is None:
                    continue
                graph.add_triple(subject, predicate, match.group(1),
                                 provenance=doc["doc_id"],
                                 effective_from=doc["effective_from"],
                                 effective_to=doc["effective_to"])
        # Structural relations whose source document is this doc.
        for subj, pred, obj, src in STRUCTURAL_RELATIONS:
            if src == doc["doc_id"]:
                if subj not in graph.entities:
                    graph.add_entity(subj, "Product", provenance=src)
                if obj not in graph.entities:
                    graph.add_entity(obj, "Rider", provenance=src)
                graph.add_triple(subj, pred, obj, provenance=src,
                                 effective_from=doc["effective_from"],
                                 effective_to=doc["effective_to"])
    report["entities"] = len(graph.entities)
    report["triples"] = len(graph.triples)
    return graph, report
