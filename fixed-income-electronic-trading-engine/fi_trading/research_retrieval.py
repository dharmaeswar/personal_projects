"""Grounded retrieval over seeded credit research notes.

A deterministic stand-in for an LLM retrieval + agent workflow: a
TF-IDF index ranks research notes for a question, and the brief
builder only states claims that cite a retrieved note. When no note
is close enough, it says so instead of inventing an answer. No live
LLM is called; the notes are synthetic text written for the demo.
"""

import math
import re
from dataclasses import dataclass

_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class ResearchNote:
    note_id: str
    title: str
    sector: str
    text: str


def seed_research_notes() -> list[ResearchNote]:
    """Synthetic research notes. Invented text for the demo, not real
    research, prices, or positions."""
    return [
        ResearchNote(
            "CR-01",
            "Investment-grade financials spreads drift wider",
            "Financials",
            "Investment grade financials spreads widened 8 bps over the "
            "last ten sessions as bank funding costs rose. Dealer axes "
            "showed more selling than buying in five year paper. "
            "Liquidity stayed adequate and no issuer breached the 400 "
            "bps stress level.",
        ),
        ResearchNote(
            "CR-02",
            "High-yield energy under stress as spreads cross 400 bps",
            "Energy",
            "High yield energy spreads crossed the 400 bps stress level "
            "this week. Widening was broad across the sector and the "
            "largest one day move was 13 bps. Traders report thinner "
            "liquidity and wider bid ask spreads in the five year tenor.",
        ),
        ResearchNote(
            "CR-03",
            "RFQ hit rates improve when quotes arrive before expiry",
            "Credit",
            "Request for quote hit rates improve when dealers quote "
            "before expiry. The best quote wins on price, and late or "
            "short quantity quotes are rejected. Execution quality is "
            "measured by slippage against the arrival mid.",
        ),
        ResearchNote(
            "CR-04",
            "Execution analytics: VWAP slippage and effective spread",
            "Credit",
            "Execution analytics track effective spread and VWAP slippage "
            "for every fill. Positive slippage is worse for the trader. "
            "Fill rate and per algo ranking help the router pick the best "
            "algo for the next slice.",
        ),
        ResearchNote(
            "CR-05",
            "Retail high yield widens on weak consumer data",
            "Retail",
            "Retail high yield spreads widened steadily after weak "
            "consumer data. The sector median rose every session in the "
            "last week. Relative value screens flag retail names as cheap "
            "versus investment grade peers.",
        ),
        ResearchNote(
            "CR-06",
            "Technology investment grade stays tight and stable",
            "Technology",
            "Technology investment grade spreads stayed tight and stable "
            "near 90 bps. Volatility was the lowest of any sector and no "
            "issuer showed a stress flag. Relative value screens flag "
            "technology names as rich versus the sector median.",
        ),
    ]


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class RetrievalIndex:
    """TF-IDF retrieval over research notes, ranked by cosine score."""

    def __init__(self, notes: list[ResearchNote]):
        self.notes = list(notes)
        self._doc_freq: dict[str, int] = {}
        self._vectors: list[dict[str, float]] = []
        n_docs = len(self.notes)
        for note in self.notes:
            terms = set(_tokens(note.title + " " + note.text))
            for term in terms:
                self._doc_freq[term] = self._doc_freq.get(term, 0) + 1
        for note in self.notes:
            counts: dict[str, int] = {}
            for term in _tokens(note.title + " " + note.text):
                counts[term] = counts.get(term, 0) + 1
            total = sum(counts.values())
            vector: dict[str, float] = {}
            for term, count in counts.items():
                idf = math.log((n_docs + 1) / (self._doc_freq[term] + 1)) + 1.0
                vector[term] = (count / total) * idf
            self._vectors.append(vector)

    def search(self, query: str, top_k: int = 3) -> list[tuple[ResearchNote, float]]:
        """Top-k notes for a query, best score first. Empty query or
        no overlap returns an empty list."""
        query_terms = _tokens(query)
        if not query_terms or not self.notes:
            return []
        counts: dict[str, int] = {}
        for term in query_terms:
            counts[term] = counts.get(term, 0) + 1
        total = sum(counts.values())
        query_vec = {t: (c / total) for t, c in counts.items()}
        query_norm = math.sqrt(sum(v * v for v in query_vec.values()))
        scored: list[tuple[ResearchNote, float]] = []
        for note, vector in zip(self.notes, self._vectors):
            dot = sum(query_vec.get(t, 0.0) * w for t, w in vector.items())
            doc_norm = math.sqrt(sum(w * w for w in vector.values()))
            score = dot / (query_norm * doc_norm) if query_norm and doc_norm else 0.0
            scored.append((note, score))
        scored.sort(key=lambda item: item[1], reverse=True)
        return [(note, score) for note, score in scored[:top_k] if score > 0.0]


@dataclass
class GroundedBrief:
    """A brief whose every claim cites a retrieved note, or an honest
    'insufficient evidence' answer when retrieval finds nothing."""

    question: str
    claims: list[dict]  # each: {"text": str, "citation": note_id}
    insufficient_evidence: bool

    def validate(self, retrieved_ids: set[str]) -> bool:
        """True only when every claim cites a note that was retrieved."""
        if self.insufficient_evidence:
            return not self.claims
        return bool(self.claims) and all(
            claim["citation"] in retrieved_ids for claim in self.claims
        )


def build_brief(index: RetrievalIndex, question: str, top_k: int = 3,
                min_score: float = 0.05) -> tuple[GroundedBrief, list[tuple[ResearchNote, float]]]:
    """Agent-style workflow: retrieve, then draft only from retrieved
    notes. The draft quotes each note's title and cites its id; no
    claim is made from outside the retrieved set."""
    results = index.search(question, top_k=top_k)
    usable = [(note, score) for note, score in results if score >= min_score]
    if not usable:
        return GroundedBrief(question, [], True), results
    claims = [
        {"text": note.title, "citation": note.note_id}
        for note, _ in usable
    ]
    return GroundedBrief(question, claims, False), results
