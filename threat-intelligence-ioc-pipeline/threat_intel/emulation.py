"""AI emulation layer (SafeMind-style) over the threat-intelligence store.

Models the shape of an AI Security Factory: a deterministic retrieval
(RAG stand-in) layer over the seeded threat intel, multi-stage attack
chains built from retrieved indicators, MITRE ATT&CK coverage analysis
against seeded detection content, scenario evaluation, a red-team
operator feedback loop, and run observability with SLO checks.

No real LLM is called and no real embeddings exist: retrieval scores
come from a deterministic hashed token vector over each indicator's
text (value, kind, threat type, campaign, technique names), so every
run is reproducible. No real attack is described: campaigns, indicators
and detection content are the synthetic seed data from feeds.py, and
the detection-content map is invented demo content, not any vendor's
real coverage.
"""

import hashlib
import re
import time

from . import store, ttp

# ATT&CK tactic order used to stage an attack chain: recon first, then
# initial access, execution, defence evasion, tool transfer, credential
# access, and command-and-control last.
TACTIC_ORDER = [
    "T1595.002",  # Active Scanning: Vulnerability Scanning
    "T1566.001",  # Phishing: Spearphishing Attachment
    "T1566.002",  # Phishing: Spearphishing Link
    "T1204.002",  # User Execution: Malicious File
    "T1059.001",  # Command and Scripting Interpreter: PowerShell
    "T1027",      # Obfuscated Files or Information
    "T1105",      # Ingress Tool Transfer
    "T1110.001",  # Brute Force: Password Guessing
    "T1071.001",  # Application Layer Protocol: Web Protocols
    "T1573.002",  # Encrypted Channel: Asymmetric Cryptography
]

# Seeded demo detection content: which techniques have a detection rule
# in this demo. T1573.002 and T1110.001 deliberately have none, so the
# coverage report always surfaces real gaps. These names are invented.
DETECTION_CONTENT = {
    "T1595.002": "scan-rate anomaly rule",
    "T1566.001": "attachment sandbox verdict rule",
    "T1566.002": "malicious-link reputation rule",
    "T1204.002": "user-execution telemetry rule",
    "T1059.001": "powershell command-line rule",
    "T1027": "packed-binary heuristic rule",
    "T1105": "ingress-transfer size rule",
    "T1071.001": "web-protocol beacon rule",
}

VECTOR_DIM = 64
TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text):
    return TOKEN_RE.findall((text or "").lower())


def _hash_token(token):
    digest = hashlib.md5(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "little") % VECTOR_DIM


def embed_text(text):
    """Deterministic hashed bag-of-words vector (stand-in for an
    embedding model). Returns a list of VECTOR_DIM floats."""
    vector = [0.0] * VECTOR_DIM
    for token in _tokens(text):
        vector[_hash_token(token)] += 1.0
    return vector


def cosine(a, b):
    """Cosine similarity between two equal-length vectors."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def indicator_text(indicator):
    """Text indexed for one indicator: value, kind, threat type,
    campaign and technique names."""
    parts = [
        indicator.get("value", ""),
        indicator.get("kind", ""),
        indicator.get("threat_type", ""),
        indicator.get("campaign", ""),
    ]
    parts.extend(t.get("technique_name", "") for t in indicator.get("ttps", []))
    return " ".join(p for p in parts if p)


class RetrievalIndex:
    """Deterministic vector index over the store's indicators."""

    def __init__(self, indicators):
        self.entries = []
        for indicator in indicators:
            text = indicator_text(indicator)
            self.entries.append((indicator, embed_text(text)))

    def retrieve(self, query, top_k=5):
        """Return [(indicator, score)] ranked by similarity, then by
        confidence, then by value so ties are stable."""
        query_vector = embed_text(query)
        scored = []
        for indicator, vector in self.entries:
            score = cosine(query_vector, vector)
            scored.append((score, indicator.get("confidence", 0),
                           indicator.get("value", ""), indicator))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return [(indicator, round(score, 4))
                for score, _, _, indicator in scored[:top_k]]


def build_attack_chain(indicators):
    """Order the distinct TTPs of the given indicators into a staged
    attack chain following TACTIC_ORDER. Returns a list of stages:
    {technique_id, technique_name, supporting_values, mean_confidence}.
    Unknown techniques (not in TACTIC_ORDER) go last, sorted by id."""
    by_technique = {}
    for indicator in indicators:
        for link in indicator.get("ttps", []):
            technique_id = link["technique_id"]
            entry = by_technique.setdefault(technique_id, {
                "technique_id": technique_id,
                "technique_name": link.get("technique_name")
                or ttp.technique_name(technique_id) or technique_id,
                "supporting_values": [],
                "confidences": [],
            })
            entry["supporting_values"].append(indicator["value"])
            entry["confidences"].append(indicator.get("confidence", 0))
    order = {tid: index for index, tid in enumerate(TACTIC_ORDER)}
    stages = sorted(
        by_technique.values(),
        key=lambda s: (order.get(s["technique_id"], len(TACTIC_ORDER)),
                       s["technique_id"]),
    )
    for stage in stages:
        stage["supporting_values"] = sorted(set(stage["supporting_values"]))
        stage["mean_confidence"] = (
            round(sum(stage["confidences"]) / len(stage["confidences"]), 1)
            if stage["confidences"] else 0.0
        )
        del stage["confidences"]
    return stages


def generate_scenarios(conn, campaign=None, top_k=5):
    """Generate one emulation scenario per campaign in the store (or
    just `campaign`). Each scenario retrieves the campaign's indicators
    through the vector index, chains their TTPs, and scores priority
    from mean indicator confidence. Returns (scenarios, retrieval_ms).
    """
    start = time.perf_counter()
    campaigns = [campaign] if campaign else [
        row["campaign"] for row in store.list_campaigns(conn)]
    scenarios = []
    for name in campaigns:
        rows = store.list_indicators(conn, campaign=name)
        if not rows:
            continue
        full = [store.get_indicator(conn, row["fingerprint"]) for row in rows]
        index = RetrievalIndex(full)
        query = " ".join(p for p in [name, "phishing malware c2"] if p)
        retrieved = index.retrieve(query, top_k=top_k)
        retrieved_indicators = [ind for ind, _ in retrieved]
        stages = build_attack_chain(retrieved_indicators)
        priority = (round(sum(ind.get("confidence", 0)
                              for ind in retrieved_indicators)
                          / len(retrieved_indicators), 1)
                    if retrieved_indicators else 0.0)
        scenarios.append({
            "scenario_id": f"emu-{name}",
            "campaign": name,
            "priority": priority,
            "stages": stages,
            "supporting_fingerprints": sorted(
                ind["fingerprint"] for ind in retrieved_indicators),
            "retrieved_values": sorted(ind["value"] for ind in retrieved_indicators),
        })
    scenarios.sort(key=lambda s: (-s["priority"], s["campaign"]))
    retrieval_ms = round((time.perf_counter() - start) * 1000, 2)
    return scenarios, retrieval_ms


def coverage_report(scenarios):
    """Coverage of the scenarios' TTPs against DETECTION_CONTENT.
    Returns {techniques_total, techniques_covered, coverage_pct, gaps}."""
    techniques = set()
    for scenario in scenarios:
        for stage in scenario["stages"]:
            techniques.add(stage["technique_id"])
    covered = sorted(tid for tid in techniques if tid in DETECTION_CONTENT)
    gaps = sorted(tid for tid in techniques if tid not in DETECTION_CONTENT)
    total = len(techniques)
    return {
        "techniques_total": total,
        "techniques_covered": len(covered),
        "coverage_pct": round(100.0 * len(covered) / total, 1) if total else 100.0,
        "covered": covered,
        "gaps": gaps,
    }


def evaluate_scenario(scenario, retrieved_fingerprints):
    """Score one scenario: groundedness is the share of its supporting
    indicators that came from the retrieval set; detection coverage is
    the share of its stages with detection content."""
    supporting = scenario["supporting_fingerprints"]
    grounded = (sum(1 for fp in supporting if fp in retrieved_fingerprints)
                / len(supporting)) if supporting else 0.0
    stages = scenario["stages"]
    covered = (sum(1 for s in stages if s["technique_id"] in DETECTION_CONTENT)
               / len(stages)) if stages else 0.0
    return {
        "scenario_id": scenario["scenario_id"],
        "groundedness": round(grounded, 2),
        "detection_coverage": round(covered, 2),
        "score": round((grounded + covered) / 2, 2),
    }


class OperatorFeedback:
    """Red-team operator feedback loop: operators approve or reject
    generated scenarios and attach tradecraft notes. Rejected
    scenarios are excluded from the recommended list on re-rank, and
    notes are kept with the scenario so the next generation run can
    reuse the expert knowledge."""

    def __init__(self):
        self.records = {}

    def record(self, scenario_id, decision, note="", operator="red-team-operator"):
        if decision not in ("approved", "rejected"):
            raise ValueError("decision must be 'approved' or 'rejected'")
        self.records[scenario_id] = {
            "decision": decision, "note": note, "operator": operator,
        }
        return self.records[scenario_id]

    def rerank(self, scenarios):
        """Recommended scenarios first (approved, then undecided, by
        priority); rejected ones last and flagged."""
        def key(scenario):
            record = self.records.get(scenario["scenario_id"])
            rank = 2
            if record is None:
                rank = 1
            elif record["decision"] == "approved":
                rank = 0
            return (rank, -scenario["priority"], scenario["campaign"])
        ranked = sorted(scenarios, key=key)
        for scenario in ranked:
            record = self.records.get(scenario["scenario_id"])
            scenario["feedback"] = record or {"decision": "undecided", "note": "", "operator": ""}
        return ranked


class EmulationMetrics:
    """Per-run observability: counts, retrieval latency, coverage and
    evaluation scores, with fixed SLO checks. Breaches are listed, not
    hidden."""

    SLO_MAX_RETRIEVAL_MS = 500.0
    SLO_MIN_MEAN_GROUNDEDNESS = 0.8

    def __init__(self):
        self.retrieval_ms = 0.0
        self.scenarios_generated = 0
        self.stages_total = 0
        self.coverage_pct = 0.0
        self.gaps = []
        self.mean_groundedness = 0.0
        self.evaluations = []

    def check_slos(self):
        breaches = []
        if self.retrieval_ms > self.SLO_MAX_RETRIEVAL_MS:
            breaches.append(
                f"retrieval latency {self.retrieval_ms}ms exceeds "
                f"{self.SLO_MAX_RETRIEVAL_MS}ms budget")
        if self.mean_groundedness < self.SLO_MIN_MEAN_GROUNDEDNESS:
            breaches.append(
                f"mean groundedness {self.mean_groundedness} below "
                f"{self.SLO_MIN_MEAN_GROUNDEDNESS}")
        return breaches

    def as_dict(self):
        return {
            "retrieval_ms": self.retrieval_ms,
            "scenarios_generated": self.scenarios_generated,
            "stages_total": self.stages_total,
            "coverage_pct": self.coverage_pct,
            "gaps": self.gaps,
            "mean_groundedness": self.mean_groundedness,
            "slo_breaches": self.check_slos(),
        }


def run_emulation(conn, campaign=None, top_k=5, feedback=None):
    """Full emulation run: generate scenarios, measure coverage,
    evaluate each one, apply operator feedback, collect metrics."""
    scenarios, retrieval_ms = generate_scenarios(conn, campaign, top_k)
    coverage = coverage_report(scenarios)
    evaluations = []
    for scenario in scenarios:
        evaluations.append(evaluate_scenario(
            scenario, set(scenario["supporting_fingerprints"])))
    if feedback is not None:
        scenarios = feedback.rerank(scenarios)
    metrics = EmulationMetrics()
    metrics.retrieval_ms = retrieval_ms
    metrics.scenarios_generated = len(scenarios)
    metrics.stages_total = sum(len(s["stages"]) for s in scenarios)
    metrics.coverage_pct = coverage["coverage_pct"]
    metrics.gaps = coverage["gaps"]
    metrics.evaluations = evaluations
    metrics.mean_groundedness = (
        round(sum(e["groundedness"] for e in evaluations) / len(evaluations), 2)
        if evaluations else 0.0)
    return {
        "scenarios": scenarios,
        "coverage": coverage,
        "evaluations": evaluations,
        "metrics": metrics.as_dict(),
    }


def render_text(report):
    lines = ["AI emulation report:"]
    metrics = report["metrics"]
    lines.append(f"  scenarios: {metrics['scenarios_generated']}, "
                 f"stages: {metrics['stages_total']}, "
                 f"retrieval: {metrics['retrieval_ms']}ms")
    coverage = report["coverage"]
    lines.append(f"  TTP coverage: {coverage['techniques_covered']}/"
                 f"{coverage['techniques_total']} ({coverage['coverage_pct']}%)")
    if coverage["gaps"]:
        lines.append("  coverage gaps (no detection content): "
                     + ", ".join(coverage["gaps"]))
    for scenario in report["scenarios"]:
        feedback = scenario.get("feedback", {})
        lines.append(f"  {scenario['scenario_id']} priority={scenario['priority']} "
                     f"feedback={feedback.get('decision', 'undecided')}")
        for stage in scenario["stages"]:
            covered = "covered" if stage["technique_id"] in DETECTION_CONTENT else "GAP"
            lines.append(f"    {stage['technique_id']} {stage['technique_name']} "
                         f"[{covered}] via {', '.join(stage['supporting_values'])}")
    for evaluation in report["evaluations"]:
        lines.append(f"  eval {evaluation['scenario_id']}: "
                     f"groundedness={evaluation['groundedness']}, "
                     f"detection_coverage={evaluation['detection_coverage']}, "
                     f"score={evaluation['score']}")
    breaches = metrics["slo_breaches"]
    lines.append("  SLOs met" if not breaches else
                 "  SLO breaches: " + "; ".join(breaches))
    return "\n".join(lines)
