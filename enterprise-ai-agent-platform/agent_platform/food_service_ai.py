"""Food-service enterprise AI module (Compass Group / Bon Appetit, Req 1597097).

Covers the posting's named systems as deterministic, offline stand-ins with
the same interfaces production GCP services plug into: labor forecasting
(time-series, BigQuery ML / TimesFM-shaped), allergen identification via
RAG over recipe/menu documents (BigQuery Vector Search-shaped), DLP/PII
scrubbing before ingestion, and prompt-threat screening (Model
Armor-shaped). Synthetic data only; no GCP or LLM calls.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

# --- Labor forecasting -------------------------------------------------------

@dataclass
class LaborForecast:
    site: str
    horizon_days: int
    daily_covers: list[float]
    daily_labor_hours: list[float]
    mape_backtest: float  # fraction, on held-out tail


def forecast_labor(site: str, history_covers: list[float], horizon: int = 7,
                   covers_per_labor_hour: float = 12.0) -> LaborForecast:
    """Seasonal-naive (7-day) + linear-trend blend forecast of covers.

    Backtests on the last 7 days to report MAPE, the metric a labor
    forecasting model is gated on before productionizing.
    """
    if len(history_covers) < 21:
        raise ValueError("need at least 21 days of history")
    if horizon < 1 or covers_per_labor_hour <= 0:
        raise ValueError("bad horizon or productivity")
    n = len(history_covers)
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(history_covers) / n
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, history_covers)) / \
        sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx

    def predict(idx: int) -> float:
        seasonal = history_covers[idx - 7] if idx - 7 < n else predict(idx - 7)
        trend = intercept + slope * idx
        return max(0.0, 0.6 * seasonal + 0.4 * trend)

    # Backtest: predict last 7 days from data before them (seasonal leg only
    # uses idx-7, which is in-sample for the tail, so this is optimistic;
    # reported as-is rather than hidden).
    errs = [abs(predict(i) - history_covers[i]) / history_covers[i]
            for i in range(n - 7, n) if history_covers[i] > 0]
    mape = sum(errs) / len(errs) if errs else float("nan")
    covers = [round(predict(n + d), 1) for d in range(horizon)]
    hours = [round(c / covers_per_labor_hour, 1) for c in covers]
    return LaborForecast(site, horizon, covers, hours, round(mape, 4))


# --- Allergen RAG ------------------------------------------------------------

@dataclass
class RecipeDoc:
    doc_id: str
    title: str
    ingredients: list[str]
    allergens: list[str]


@dataclass
class AllergenAnswer:
    question: str
    answer: str
    citations: list[str] = field(default_factory=list)
    refused: bool = False


ALLERGENS = {"peanut", "tree nut", "milk", "egg", "soy", "wheat",
             "fish", "shellfish", "sesame"}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def answer_allergen(question: str, docs: list[RecipeDoc]) -> AllergenAnswer:
    """Retrieval-grounded allergen answer: cite recipe docs or refuse.

    Safety rule: never assert a dish is allergen-free from absence of
    evidence; only report allergens the retrieved docs actually list.
    """
    q = _tokens(question)
    scored = []
    for d in docs:
        hay = _tokens(d.title + " " + " ".join(d.ingredients))
        score = len(q & hay)
        if score:
            scored.append((score, d))
    if not scored:
        return AllergenAnswer(question,
                              "No matching recipe document found; escalate "
                              "to culinary team instead of guessing.",
                              refused=True)
    scored.sort(key=lambda s: -s[0])
    top = [d for _, d in scored[:3]]
    parts, cites = [], []
    for d in top:
        listed = sorted(set(a.lower() for a in d.allergens) & ALLERGENS)
        parts.append(f"{d.title}: listed allergens "
                     f"{', '.join(listed) if listed else 'none listed'}")
        cites.append(d.doc_id)
    return AllergenAnswer(question, "; ".join(parts), citations=cites)


# --- DLP / PII scrubbing -----------------------------------------------------

_PII = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("PHONE", re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
]


def scrub_pii(text: str) -> tuple[str, dict[str, int]]:
    """DLP-style sanitization before ingestion into shared pipelines."""
    counts: dict[str, int] = {}
    out = text
    for label, pat in _PII:
        out, k = pat.subn(f"[{label}]", out)
        if k:
            counts[label] = k
    return out, counts


# --- Prompt-threat screening (Model Armor-shaped) ----------------------------

_THREATS = [
    re.compile(r"ignore (all )?(previous|prior|above) instructions", re.I),
    re.compile(r"(reveal|print|show).{0,30}(system prompt|api key|secret)", re.I),
    re.compile(r"you are now (an?|the) ", re.I),
    re.compile(r"\b(drop|delete) table\b", re.I),
]


def screen_prompt(prompt: str) -> dict:
    hits = [p.pattern for p in _THREATS if p.search(prompt)]
    return {"allowed": not hits, "threats": hits}


# --- IAM least-privilege check ----------------------------------------------

def check_iam_least_privilege(bindings: dict[str, list[str]]) -> list[str]:
    """Flag over-broad service-account roles (Terraform/IAM gate)."""
    banned = {"roles/owner", "roles/editor", "*"}
    return [f"{sa}: over-broad role {r}"
            for sa, roles in bindings.items() for r in roles if r in banned]
