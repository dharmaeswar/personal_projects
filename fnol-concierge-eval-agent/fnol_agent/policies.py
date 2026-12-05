"""Synthetic policy and coverage documents, plus token-overlap retrieval.

All data is synthetic and seeded. No real policies, carriers, or
policyholders are involved.
"""

import re

# Three synthetic auto policies. Each coverage document is a short text
# chunk the agent may retrieve and must cite when answering coverage
# questions.
POLICIES = {
    "POL-1001": {
        "holder": "Alex Morgan",
        "vehicle": "2021 Honda Accord",
        "coverage_docs": [
            {
                "id": "POL-1001-COLL",
                "text": "Collision coverage: limit 25000 dollars per occurrence, "
                        "deductible 500 dollars. Covers damage to your vehicle from "
                        "a collision with another vehicle or object.",
            },
            {
                "id": "POL-1001-LIAB",
                "text": "Liability coverage: bodily injury limit 100000 dollars per "
                        "person and 300000 dollars per occurrence; property damage "
                        "limit 50000 dollars per occurrence.",
            },
            {
                "id": "POL-1001-RENTAL",
                "text": "Rental reimbursement: up to 40 dollars per day, maximum "
                        "1200 dollars per claim, while your vehicle is being repaired.",
            },
        ],
    },
    "POL-1002": {
        "holder": "Priya Nair",
        "vehicle": "2023 Tesla Model 3",
        "coverage_docs": [
            {
                "id": "POL-1002-COLL",
                "text": "Collision coverage: limit 50000 dollars per occurrence, "
                        "deductible 1000 dollars. Covers damage to your vehicle from "
                        "a collision with another vehicle or object.",
            },
            {
                "id": "POL-1002-COMP",
                "text": "Comprehensive coverage: limit 50000 dollars per occurrence, "
                        "deductible 250 dollars. Covers theft, fire, hail, and "
                        "animal strikes.",
            },
        ],
    },
    "POL-1003": {
        "holder": "Jordan Lee",
        "vehicle": "2019 Ford F-150",
        "coverage_docs": [
            {
                "id": "POL-1003-LIAB",
                "text": "Liability coverage: bodily injury limit 50000 dollars per "
                        "person and 100000 dollars per occurrence; property damage "
                        "limit 25000 dollars per occurrence.",
            },
            {
                "id": "POL-1003-COLL",
                "text": "Collision coverage: limit 15000 dollars per occurrence, "
                        "deductible 1000 dollars. Covers damage to your vehicle from "
                        "a collision with another vehicle or object.",
            },
        ],
    },
}


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def retrieve(policy_id, query, top_k=1):
    """Token-overlap retrieval over one policy's coverage documents.

    Returns a list of (doc, score) pairs, best first. Score is the size of
    the token overlap between the query and the document, so a coverage
    answer can be checked against the exact document it cites.
    """
    policy = POLICIES.get(policy_id)
    if policy is None:
        raise ValueError(f"unknown policy {policy_id}")
    query_tokens = _tokens(query)
    scored = []
    for doc in policy["coverage_docs"]:
        score = len(query_tokens & _tokens(doc["text"]))
        scored.append((doc, score))
    scored.sort(key=lambda pair: (-pair[1], pair[0]["id"]))
    return scored[:top_k]


def get_policy(policy_id):
    policy = POLICIES.get(policy_id)
    if policy is None:
        raise ValueError(f"unknown policy {policy_id}")
    return policy
