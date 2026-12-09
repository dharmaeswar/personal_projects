"""Deterministic synthetic corpus of policy documents.

Every document is invented for this project: no real bill, regulation,
filing, or litigation text is reproduced. The corpus exists so the
research agent, the invention harvester, and the compliance scan have
real (synthetic) material to work on.
"""

import re

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with",
    "is", "are", "be", "by", "as", "at", "from", "that", "this", "it",
    "what", "how", "do", "does", "should", "under", "per", "about",
}

TOPICS = ("ai-safety", "privacy", "copyright", "competition", "transparency")


def _doc(doc_id, kind, jurisdiction, date, title, text, obligations, topics):
    return {
        "doc_id": doc_id,
        "kind": kind,
        "jurisdiction": jurisdiction,
        "date": date,
        "title": title,
        "text": text,
        "obligations": obligations,
        "topics": topics,
    }


def build_corpus():
    """Return the fixed 12-document synthetic policy corpus."""
    return [
        _doc(
            "POL-001", "bill", "US Federal", "2026-03-04",
            "Frontier Model Transparency and Reporting Act (draft)",
            "A draft federal bill requiring developers of frontier models to "
            "publish capability evaluations, disclose training compute, and "
            "report serious incidents to a federal AI safety office within "
            "72 hours of discovery.",
            ["Publish capability evaluations before deployment",
             "Disclose training compute above the reporting threshold",
             "Report serious incidents within 72 hours"],
            ("ai-safety", "transparency"),
        ),
        _doc(
            "POL-002", "regulation", "California", "2026-01-15",
            "California Automated Decision Systems Disclosure Rule",
            "A state regulation requiring operators of automated decision "
            "systems used in hiring and lending to disclose the use of the "
            "system, keep decision logs for three years, and offer a human "
            "review path on request.",
            ["Disclose automated decision system use to affected people",
             "Retain decision logs for three years",
             "Offer human review on request"],
            ("privacy", "transparency"),
        ),
        _doc(
            "POL-003", "guidance", "US Federal", "2026-05-20",
            "Federal Trade Commission Guidance on AI Advertising Claims",
            "Agency guidance that advertising claims about AI capability must "
            "be substantiated, that unqualified claims of human-level "
            "performance are deceptive, and that testimonials must reflect "
            "typical results.",
            ["Substantiate AI capability claims before publication",
             "Avoid unqualified human-level performance claims"],
            ("competition", "transparency"),
        ),
        _doc(
            "POL-004", "regulation", "EU", "2026-02-11",
            "EU AI Act Conformity Annex for General-Purpose Models",
            "Annex setting conformity duties for general-purpose AI models "
            "with systemic risk: model evaluations, incident reporting, "
            "cybersecurity duties, and technical documentation kept current.",
            ["Maintain current technical documentation",
             "Run model evaluations and report serious incidents",
             "Meet cybersecurity duties for systemic-risk models"],
            ("ai-safety", "transparency"),
        ),
        _doc(
            "POL-005", "filing", "US Federal", "2026-04-02",
            "Response to Request for Information on AI Copyright Training",
            "A filed response arguing that training on publicly available "
            "text is fair use, that opt-out registries should be respected "
            "where offered, and that output filters should block near-verbatim "
            "reproduction of copyrighted works.",
            ["Respect publisher opt-out registries where offered",
             "Filter outputs that reproduce copyrighted text verbatim"],
            ("copyright",),
        ),
        _doc(
            "POL-006", "litigation", "US Federal", "2026-06-18",
            "High-Tech Patent Infringement Complaint (synthetic docket)",
            "A synthetic complaint alleging infringement of three patents "
            "covering retrieval-augmented answer generation, with claims "
            "over query rewriting, source ranking, and citation rendering.",
            ["Preserve source code and experiment logs under hold",
             "Respond to claim charts within the court deadline"],
            ("copyright", "competition"),
        ),
        _doc(
            "POL-007", "regulation", "California", "2026-03-28",
            "California Consumer Privacy Rule: Automated Profiling",
            "A privacy rule giving consumers the right to opt out of "
            "automated profiling, to know the logic involved, and to have "
            "profiling data deleted on request.",
            ["Honor profiling opt-outs within 45 days",
             "Disclose profiling logic in plain language",
             "Delete profiling data on verified request"],
            ("privacy",),
        ),
        _doc(
            "POL-008", "guidance", "US Federal", "2026-07-09",
            "SEC Staff Bulletin on AI-Washing in Public Filings",
            "Staff guidance warning issuers against overstating AI capability "
            "in filings and requiring that AI risk disclosures match actual "
            "deployed use.",
            ["Match AI risk disclosures to deployed use",
             "Remove unsubstantiated AI capability claims from filings"],
            ("competition", "transparency"),
        ),
        _doc(
            "POL-009", "bill", "US Federal", "2026-08-14",
            "AI Workforce Impact Disclosure Bill (draft)",
            "A draft bill requiring large employers to disclose the share of "
            "roles materially changed by AI deployment and to report "
            "retraining spend annually.",
            ["Disclose share of roles materially changed by AI",
             "Report annual retraining spend"],
            ("transparency",),
        ),
        _doc(
            "POL-010", "regulation", "EU", "2026-04-30",
            "EU Data Protection Rule: AI Training Data Provenance",
            "A rule requiring controllers to keep provenance records for "
            "personal data used in AI training, including source, lawful "
            "basis, and retention period.",
            ["Keep provenance records for training personal data",
             "Record lawful basis and retention per data source"],
            ("privacy", "ai-safety"),
        ),
        _doc(
            "POL-011", "filing", "US Federal", "2026-09-01",
            "Comment on Proposed Rule for AI Agent Identity Disclosure",
            "A filed comment supporting disclosure when an AI agent acts on a "
            "user's behalf in commerce, with exceptions for internal tooling "
            "and a 12-month implementation window.",
            ["Disclose agent identity in commercial transactions",
             "Implement disclosure within 12 months of a final rule"],
            ("transparency", "competition"),
        ),
        _doc(
            "POL-012", "guidance", "California", "2026-10-05",
            "California Attorney General Guidance on AI Chatbots and Minors",
            "Guidance that chatbots directed at minors must avoid "
            "manipulative design, must not collect minors' data for "
            "profiling, and must surface a human contact path.",
            ["Avoid manipulative design in chatbots directed at minors",
             "Do not profile minors' data",
             "Surface a human contact path"],
            ("privacy", "ai-safety"),
        ),
    ]


def tokenize(text):
    """Lowercase word tokens minus stopwords."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if w not in STOPWORDS]


def search(corpus, query, top_k=3):
    """Rank documents by token overlap with the query; ties break by doc_id."""
    query_tokens = set(tokenize(query))
    scored = []
    for doc in corpus:
        doc_tokens = set(tokenize(doc["title"] + " " + doc["text"]))
        overlap = len(query_tokens & doc_tokens)
        scored.append((overlap, doc["doc_id"], doc))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [doc for _, _, doc in scored[:top_k]]


def by_topic(corpus, topic):
    """Documents tagged with a topic, in doc_id order."""
    return [d for d in corpus if topic in d["topics"]]
