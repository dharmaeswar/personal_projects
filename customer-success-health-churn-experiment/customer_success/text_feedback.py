"""Customer and dealer feedback text analysis: NLP over support comments.

Seeded synthetic feedback tied to the same customers as `data.generate`:
each comment is one short free-text note (a support ticket note, survey
comment or dealer call note). The module turns unstructured text into
structured signals a Customer Analytics team can act on:

- theme tagging from a keyword lexicon (a small semantic layer: words and
  phrases map to the business topic they mean, e.g. "crash" / "outage" mean
  reliability, "setup" / "getting started" mean onboarding);
- lexicon sentiment in [-1, 1];
- theme-by-health-band and theme-vs-churn tables that show which topics
  predict churn, so the team knows what to fix first.

Standard library only, like the rest of this project. All feedback is
synthetic and seeded; nothing here is real customer or dealer text.
"""
import re
import random

# Theme -> keywords and phrases. A phrase match counts once per theme.
THEMES = {
    "onboarding": ("setup", "onboarding", "getting started", "first invoice",
                   "guided setup", "sign up", "signup"),
    "support": ("support", "ticket", "wait", "waiting", "response",
                "help desk", "agent", "callback"),
    "reliability": ("crash", "crashes", "outage", "slow", "downtime", "bug",
                    "error", "freezes", "unreliable"),
    "pricing": ("price", "pricing", "cost", "expensive", "billing",
                "charge", "charged", "invoice"),
    "features": ("feature", "missing", "integration", "report", "export",
                 "automation", "dashboard"),
    "training": ("training", "tutorial", "documentation", "docs", "learn",
                 "confusing", "how to"),
}

POSITIVE = frozenset(
    "love great excellent helpful easy fast smooth wonderful fantastic "
    "pleased happy satisfied brilliant seamless quick".split()
)
NEGATIVE = frozenset(
    "hate terrible awful broken slow frustrating confusing disappointing "
    "useless painful angry upset worst horrible annoying".split()
)

# One template per (theme, tone). {placeholders} keep comments varied.
_TEMPLATES = {
    ("onboarding", "neg"): [
        "setup took forever and getting started was confusing",
        "the guided setup kept failing on the first invoice step",
        "onboarding was painful, we needed help just to sign up",
    ],
    ("onboarding", "pos"): [
        "getting started was easy, the guided setup just worked",
        "onboarding was smooth and the first invoice went out fast",
    ],
    ("support", "neg"): [
        "support took days to respond and the ticket went nowhere",
        "waiting on hold for support again, no callback at all",
        "the support agent closed the ticket without fixing anything",
    ],
    ("support", "pos"): [
        "support was great, fast response and the ticket was fixed quickly",
        "the help desk agent was helpful and solved it on one call",
    ],
    ("reliability", "neg"): [
        "the app crashes every morning and we lose work",
        "another outage today, slow and unreliable all week",
        "errors keep appearing and the dashboard freezes constantly",
    ],
    ("reliability", "pos"): [
        "rock solid lately, no crashes and everything is fast",
        "reliability has been excellent, no downtime this month",
    ],
    ("pricing", "neg"): [
        "pricing is too expensive for what we actually use",
        "the billing charge was wrong and cost us extra this month",
        "unexpected charges on the invoice again, very frustrating",
    ],
    ("pricing", "pos"): [
        "pricing is fair and the billing is clear every month",
        "good value, the cost matches what the team gets from it",
    ],
    ("features", "neg"): [
        "missing the export feature we need for monthly reports",
        "no integration with our tools, the dashboard is limited",
        "the report automation we asked for still is not there",
    ],
    ("features", "pos"): [
        "the new report export is excellent and saves us hours",
        "love the dashboard and the automation features work well",
    ],
    ("training", "neg"): [
        "training is confusing and the documentation is out of date",
        "no tutorial for the new workflow, we had to learn by trial",
        "the docs are hard to follow and the how to guides are missing",
    ],
    ("training", "pos"): [
        "the training tutorial was clear and easy to follow",
        "great documentation, the team learned the workflow quickly",
    ],
}

_WORD_RE = re.compile(r"[a-z]+")

# Phrases whose words would otherwise misfire a different theme.
# e.g. "first invoice" is onboarding, not pricing; check phrases first.
_PHRASE_THEMES = {}
for _theme, _keys in THEMES.items():
    for _k in _keys:
        if " " in _k:
            _PHRASE_THEMES[_k] = _theme


def tokenize(text):
    """Lowercase word tokens; empty or non-text input gives []."""
    if not isinstance(text, str):
        return []
    return _WORD_RE.findall(text.lower())


def tag_themes(text):
    """Return the sorted list of themes whose keywords appear in text."""
    if not isinstance(text, str) or not text.strip():
        return []
    lowered = text.lower()
    found = set()
    consumed = set()
    for phrase, theme in _PHRASE_THEMES.items():
        if phrase in lowered:
            found.add(theme)
            consumed.update(phrase.split())
    tokens = set(tokenize(text)) - consumed
    for theme, keys in THEMES.items():
        if any(k in tokens for k in keys if " " not in k):
            found.add(theme)
    return sorted(found)


def sentiment(text):
    """Lexicon sentiment in [-1, 1]; 0 when no sentiment word appears."""
    tokens = tokenize(text)
    pos = sum(1 for t in tokens if t in POSITIVE)
    neg = sum(1 for t in tokens if t in NEGATIVE)
    if pos + neg == 0:
        return 0.0
    return round((pos - neg) / (pos + neg), 3)


def analyze_feedback(text):
    """One dict per comment: themes, sentiment score and token count."""
    tokens = tokenize(text)
    return {
        "text": text if isinstance(text, str) else "",
        "themes": tag_themes(text),
        "sentiment": sentiment(text),
        "tokens": len(tokens),
    }


def generate_feedback(customers, seed=20261208):
    """Seeded synthetic comments for a list of customers from data.generate.

    Low-engagement customers comment more, and negatively; high-engagement
    customers comment less, and positively. Returns a list of dicts with
    customer_id, text, themes and sentiment. Deterministic for a fixed seed.
    """
    rng = random.Random(seed)
    out = []
    theme_names = sorted(THEMES)
    for c in customers:
        latent = c["latent"]
        # Unhappy customers speak up: 0-2 comments, more when latent is low.
        p_comment = 0.55 - 0.35 * latent
        n = 0
        if rng.random() < p_comment:
            n = 1
            if rng.random() < 0.25:
                n = 2
        for _ in range(n):
            # Negative tone dominates for low latent, positive for high.
            tone = "neg" if rng.random() > latent else "pos"
            # Struggling customers complain about support/reliability most.
            weights = [1.0] * len(theme_names)
            if tone == "neg":
                weights[theme_names.index("support")] = 2.0
                weights[theme_names.index("reliability")] = 2.0
            theme = rng.choices(theme_names, weights=weights)[0]
            text = rng.choice(_TEMPLATES[(theme, tone)])
            out.append({"customer_id": c["customer_id"], **analyze_feedback(text)})
    return out


def theme_churn_table(customers, feedback):
    """Per theme: customers mentioning it, their churn rate, and the rest.

    Churn rate = share not retained. Returns one row per theme that appears.
    """
    by_customer = {}
    for c in customers:
        by_customer[c["customer_id"]] = c
    mentioned = {t: set() for t in THEMES}
    for f in feedback:
        for t in f["themes"]:
            mentioned[t].add(f["customer_id"])

    def _churn_rate(ids):
        if not ids:
            return None
        churned = sum(1 for i in ids if not by_customer[i]["retained"])
        return round(churned / len(ids), 3)

    rows = []
    all_ids = set(by_customer)
    for theme in sorted(THEMES):
        ids = mentioned[theme]
        if not ids:
            continue
        rows.append({
            "theme": theme,
            "customers_mentioning": len(ids),
            "churn_rate_mentioning": _churn_rate(ids),
            "churn_rate_not_mentioning": _churn_rate(all_ids - ids),
        })
    return rows


def sentiment_by_band(customers, feedback):
    """Mean comment sentiment per health band (Healthy / Watch / At-Risk)."""
    from .health import health_score, health_band

    band_scores = {}
    for f in feedback:
        c = next(c for c in customers if c["customer_id"] == f["customer_id"])
        band = health_band(health_score(c))
        band_scores.setdefault(band, []).append(f["sentiment"])
    return {
        band: round(sum(v) / len(v), 3) for band, v in sorted(band_scores.items())
    }


def text_features_for(customer_id, feedback):
    """Text-derived features for one customer: theme flags + mean sentiment.

    Keys are stable so they can be appended to the churn feature table:
    one 0/1 flag per theme and the customer's mean comment sentiment
    (0.0 when the customer left no comment).
    """
    rows = [f for f in feedback if f["customer_id"] == customer_id]
    feats = {f"theme_{t}": 0 for t in THEMES}
    for f in rows:
        for t in f["themes"]:
            feats[f"theme_{t}"] = 1
    feats["mean_sentiment"] = (
        round(sum(f["sentiment"] for f in rows) / len(rows), 3) if rows else 0.0
    )
    return feats
