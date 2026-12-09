"""Seeded synthetic knowledge base and multi-step tasks.

The corpus models the scattered knowledge a real team accumulates: design
docs, recorded decisions, meeting notes and chat messages, each with a
trust score (how authoritative the source is) and an age in days (how
fresh it is). A task is a multi-step piece of knowledge work; it can only
be completed correctly when the agent's selected context contains every
ground-truth item the task needs. Nothing here is real company data.
"""

import random

TOPICS = {
    "pricing-launch": [
        "pricing", "tier", "discount", "quote", "margin", "annual", "seat",
        "overage", "trial", "invoice",
    ],
    "onboarding-revamp": [
        "onboarding", "checklist", "workspace", "template", "invite",
        "tutorial", "setup", "import", "migration", "welcome",
    ],
    "agent-rollout": [
        "agent", "autonomy", "guardrail", "approval", "tool", "handoff",
        "escalation", "audit", "policy", "pilot",
    ],
    "billing-migration": [
        "billing", "subscription", "proration", "dunning", "refund",
        "tax", "ledger", "invoice", "chargeback", "renewal",
    ],
    "search-quality": [
        "search", "ranking", "relevance", "index", "query", "recall",
        "precision", "snippet", "facet", "synonym",
    ],
    "support-automation": [
        "support", "triage", "macro", "sla", "escalation", "ticket",
        "deflection", "kb", "churn", "csat",
    ],
}

FILLER = [
    "update", "note", "follow", "review", "team", "week", "plan", "draft",
    "sync", "share", "ask", "check", "file", "link", "thread", "status",
]

KINDS = ["doc", "decision", "meeting", "message"]

# Decisions are the most authoritative source; chat messages the least.
TRUST_RANGE = {
    "decision": (0.75, 1.00),
    "doc": (0.55, 0.90),
    "meeting": (0.35, 0.75),
    "message": (0.15, 0.55),
}


class Item:
    """One knowledge item in the corpus."""

    def __init__(self, item_id, topic, kind, trust, age_days, text):
        self.id = item_id
        self.topic = topic
        self.kind = kind
        self.trust = trust
        self.age_days = age_days
        self.text = text

    def tokens(self):
        return self.text.split()

    def freshness(self):
        """1.0 when written today, decaying toward 0 over ~90 days."""
        return 1.0 / (1.0 + self.age_days / 30.0)


class Task:
    """One multi-step knowledge-work task with ground-truth context."""

    def __init__(self, task_id, topic, query, needed_ids):
        self.id = task_id
        self.topic = topic
        self.query = query
        self.needed_ids = needed_ids


def generate_corpus(seed=0, n_items=120):
    """Build a seeded corpus of knowledge items across all topics."""
    rng = random.Random(seed)
    items = []
    topics = list(TOPICS)
    for i in range(n_items):
        topic = topics[i % len(topics)]
        kind = rng.choices(
            KINDS, weights=[0.30, 0.25, 0.25, 0.20], k=1
        )[0]
        lo, hi = TRUST_RANGE[kind]
        trust = round(rng.uniform(lo, hi), 3)
        age_days = rng.randint(1, 365)
        words = rng.sample(TOPICS[topic], k=rng.randint(5, 8))
        words += rng.sample(FILLER, k=rng.randint(3, 6))
        rng.shuffle(words)
        items.append(
            Item(
                item_id=i,
                topic=topic,
                kind=kind,
                trust=trust,
                age_days=age_days,
                text=" ".join(words),
            )
        )
    return items


def generate_tasks(corpus, seed=0, n_tasks=40):
    """Build tasks; each needs 2-4 items, biased to decisions and docs.

    Needed items are chosen among high-trust, fresh items of the task
    topic, so a retriever that ignores trust and freshness will surface
    stale, low-trust distractors that share the same keywords.
    """
    rng = random.Random(seed + 1000)
    by_topic = {}
    for item in corpus:
        by_topic.setdefault(item.topic, []).append(item)
    tasks = []
    topics = list(TOPICS)
    for t in range(n_tasks):
        topic = topics[t % len(topics)]
        pool = sorted(
            by_topic[topic],
            key=lambda it: (-it.trust, it.age_days),
        )
        # Needed items: mostly the authoritative ones, one may be ordinary.
        n_needed = rng.randint(2, 4)
        head = pool[:8]
        needed = rng.sample(head, k=min(n_needed, len(head)))
        query_words = []
        for item in needed:
            query_words += rng.sample(
                item.tokens(), k=min(3, len(item.tokens()))
            )
        query_words += rng.sample(TOPICS[topic], k=3)
        tasks.append(
            Task(
                task_id=t,
                topic=topic,
                query=" ".join(query_words),
                needed_ids=sorted(item.id for item in needed),
            )
        )
    return tasks


def split_tasks(tasks, train_frac=0.5):
    """Deterministic train/test split by task id."""
    train = [t for t in tasks if t.id % 2 == 0]
    test = [t for t in tasks if t.id % 2 == 1]
    assert len(train) + len(test) == len(tasks)
    return train, test
