"""Seeded synthetic enterprise knowledge-base corpus for hybrid search.

All documents are invented, seeded (seed 42), and about generic internal
topics. No real Cisco, customer, or employee data is used, and nothing here
claims production experience operating Elasticsearch, Dataflow, or GCP.
The corpus exists so retrieval, re-ranking, and relevance measurement can
be exercised end to end on the same queries and ground truth every run.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens; the same tokenizer feeds BM25, the
    TF-IDF vector side, and the re-ranker so scores stay comparable."""
    return TOKEN_RE.findall(text.lower())


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    body: str
    section: str
    # Days since the document was last updated; the re-ranker uses it as a
    # freshness feature. Smaller is fresher.
    age_days: int

    def text(self) -> str:
        return f"{self.title}. {self.body}"


@dataclass(frozen=True)
class Query:
    query_id: str
    text: str
    # Graded relevance: doc_id -> 0 (not relevant), 1 (partially), 2 (highly).
    judged: dict[str, int] = field(default_factory=dict)


def build_corpus() -> list[Document]:
    return [
        Document("KB-101", "VPN setup for remote employees",
                 "Install the company VPN client on your laptop, sign in with single sign-on, and pick the "
                 "nearest gateway. Split tunneling routes only internal traffic through the "
                 "VPN. If the client fails to connect, clear the cached profile and retry.",
                 "IT Support", 12),
        Document("KB-102", "Resetting a forgotten VPN password",
                 "Use the self-service password portal to reset a VPN password. The reset "
                 "link expires after 30 minutes. After three failed sign-in attempts the "
                 "account locks for 15 minutes before another try is allowed.",
                 "IT Support", 90),
        Document("KB-103", "Kubernetes deployment runbook",
                 "Deploy services with kubectl apply against the staging namespace first. "
                 "Check pod readiness and rollout status before promoting to production. "
                 "Roll back with kubectl rollout undo when error rates rise after a deploy.",
                 "Platform Engineering", 5),
        Document("KB-104", "Kubernetes cluster autoscaling guide",
                 "Configure the horizontal pod autoscaler with CPU and memory targets. The "
                 "cluster autoscaler adds nodes when pending pods cannot be scheduled. "
                 "Review node utilization weekly to keep scaling costs under control.",
                 "Platform Engineering", 40),
        Document("KB-105", "Expense report policy",
                 "Submit expenses within 30 days of the purchase date. Receipts are required "
                 "above 25 dollars. Meals with clients need the attendee list attached. "
                 "Reports route to the manager first, then to finance for payment.",
                 "Finance", 200),
        Document("KB-106", "Travel booking approval process",
                 "Book travel through the approved portal after manager approval. Flights "
                 "over 6 hours may be booked in premium economy. Keep boarding passes for "
                 "reimbursement and file the trip report within 5 business days.",
                 "Finance", 150),
        Document("KB-107", "Incident response severity levels",
                 "Severity 1 incidents page the on-call engineer and open a war room within "
                 "15 minutes. Severity 2 incidents get a response within 1 hour. Every "
                 "incident needs a timeline, a root cause, and a follow-up action list.",
                 "Site Reliability", 8),
        Document("KB-108", "On-call rotation handover checklist",
                 "The outgoing on-call engineer hands over open incidents, pending alerts, "
                 "and known flaky monitors. Update the runbook links and confirm the new "
                 "on-call engineer can reach the paging system before the rotation starts.",
                 "Site Reliability", 60),
        Document("KB-109", "New hire laptop provisioning",
                 "Laptops ship with disk encryption and the standard software image. New "
                 "hires sign in once on the corporate network to receive certificates. "
                 "Report a missing laptop to IT within 24 hours so it can be locked remotely.",
                 "IT Support", 25),
        Document("KB-110", "Code review guidelines",
                 "Every change needs at least one reviewer who did not write the code. Keep "
                 "changes small and focused so review stays fast. Automated tests must pass "
                 "before merge, and reviewers check for secrets in every diff.",
                 "Engineering", 18),
        Document("KB-111", "Data retention and deletion schedule",
                 "Customer logs are retained for 90 days, then deleted automatically. "
                 "Financial records are kept for 7 years. Deletion jobs run nightly and "
                 "write an audit record for every deleted partition.",
                 "Data Governance", 30),
        Document("KB-112", "Phishing email reporting steps",
                 "Report a suspected phishing email with the report button in the mail "
                 "client. Do not click links or download attachments from unknown senders. "
                 "Security confirms receipt and blocks the sender domain when confirmed.",
                 "Security", 3),
    ]


def build_queries() -> list[Query]:
    return [
        Query("Q1", "how do I set up VPN on my laptop",
              {"KB-101": 2, "KB-102": 1, "KB-109": 1}),
        Query("Q2", "deploy a service to Kubernetes production",
              {"KB-103": 2, "KB-104": 1}),
        Query("Q3", "what happens after three failed VPN sign-in attempts",
              {"KB-102": 2, "KB-101": 1}),
        Query("Q4", "severity 1 incident response time",
              {"KB-107": 2, "KB-108": 1}),
        Query("Q5", "how do I submit expenses and what receipts are needed",
              {"KB-105": 2, "KB-106": 1}),
        Query("Q6", "report a phishing email",
              {"KB-112": 2}),
    ]
