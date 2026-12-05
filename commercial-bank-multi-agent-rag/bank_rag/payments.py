"""Merchant-payments extension (added Dec 2026 for the Worldpay / Global
Payments Senior Associate AI Engineer role).

The same multi-agent RAG shape as the commercial-bank pipeline, pointed at
a payments domain instead of a lending one: a conversational AI assistant
for a payments operations team that answers questions about merchant
authorization rates, chargeback rates and processing cost from retrieved
evidence only, then checks every answer against network thresholds.

All merchants, figures and memos are synthetic and invented. No real
merchant, cardholder or transaction data is used. No real LLM or API calls:
the analyst is a deterministic rule-based policy with seeded data, so
every run is reproducible offline. A real LLM (LangChain / LangGraph)
agent plugs into the same `plan / retrieve / answer / validate`
interfaces, and the TF-IDF ranker in `retrieval.py` is the documented
stand-in for an embedding model plus a vector database.
"""

import re

from .context import build_context
from .retrieval import TextIndex, tokenize

# Network-style operating thresholds every merchant is checked against.
MAX_CHARGEBACK_RATE_PCT = 1.00
MIN_AUTHORIZATION_RATE_PCT = 95.00

MERCHANTS = {
    "Harbor Lane Outfitters": {
        "transactions": 48000,
        "approved": 46320,
        "chargebacks": 312,
        "gross_volume": 6.40,
        "interchange_fees": 0.14,
    },
    "Cascade Bistro Group": {
        "transactions": 92000,
        "approved": 86940,
        "chargebacks": 1104,
        "gross_volume": 4.10,
        "interchange_fees": 0.10,
    },
    "Northpeak Travel Co": {
        "transactions": 31000,
        "approved": 30115,
        "chargebacks": 186,
        "gross_volume": 9.80,
        "interchange_fees": 0.20,
    },
}

MEMOS = {
    "Harbor Lane Outfitters": (
        "Harbor Lane Outfitters is an outdoor retail chain. Settlement runs "
        "next business day and the authorization retry logic recovers most "
        "soft declines. Chargebacks cluster on card-not-present orders where "
        "the delivery address changed after checkout. No fraud ring is "
        "suspected; the pattern matches friendly fraud on high-value gear."
    ),
    "Cascade Bistro Group": (
        "Cascade Bistro Group runs quick-service restaurants. Settlement "
        "lags two business days because weekend batches clear on Monday. "
        "Authorization failures spike at lunch peak when the terminal "
        "queue backs up, and chargebacks rose after a new delivery partner "
        "started taking orders without address verification. The partner "
        "flow is being fixed this month."
    ),
    "Northpeak Travel Co": (
        "Northpeak Travel Co sells guided trips. Settlement runs same day "
        "for card-present bookings and next day for online bookings. "
        "Authorization rates improved after 3-D Secure was enabled for "
        "high-value bookings. Chargebacks are mostly duplicate charges "
        "from a retry bug that was fixed in October."
    ),
}

FIGURE_RE = re.compile(
    r"reported (transactions|approved transactions|chargebacks|"
    r"gross volume|interchange fees) of ([\d.]+)")

METRIC_KEYS = {
    "transactions": "transactions",
    "approved transactions": "approved",
    "chargebacks": "chargebacks",
    "gross volume": "gross_volume",
    "interchange fees": "interchange_fees",
}


def payments_statement_text(name, figures):
    """One plain-text fact sentence per figure, so retrieval can cite it."""
    return (
        f"{name} reported transactions of {figures['transactions']}. "
        f"{name} reported approved transactions of {figures['approved']}. "
        f"{name} reported chargebacks of {figures['chargebacks']}. "
        f"{name} reported gross volume of {figures['gross_volume']:.2f} "
        f"million dollars. "
        f"{name} reported interchange fees of "
        f"{figures['interchange_fees']:.2f} million dollars."
    )


def thresholds_text(name):
    return (
        f"{name} is subject to a maximum chargeback rate of "
        f"{MAX_CHARGEBACK_RATE_PCT:.2f} percent and a minimum "
        f"authorization rate of {MIN_AUTHORIZATION_RATE_PCT:.2f} percent."
    )


def build_payments_corpus():
    """Return a list of documents: {doc_id, borrower, kind, text}.

    `borrower` keeps the merchant name so the shared context builder
    (which keys chunks by borrower) works unchanged.
    """
    docs = []
    for name, figures in MERCHANTS.items():
        docs.append({
            "doc_id": f"{name}|payments",
            "borrower": name,
            "kind": "payments",
            "text": payments_statement_text(name, figures),
        })
        docs.append({
            "doc_id": f"{name}|memo",
            "borrower": name,
            "kind": "memo",
            "text": MEMOS[name],
        })
        docs.append({
            "doc_id": f"{name}|thresholds",
            "borrower": name,
            "kind": "thresholds",
            "text": thresholds_text(name),
        })
    return docs


def find_merchant(question):
    lowered = question.lower()
    for name in MERCHANTS:
        if name.lower() in lowered:
            return name
    return None


def figures_from_payments_context(chunks):
    """Parse merchant figures out of packed context chunks."""
    figures = {}
    for chunk in chunks:
        for metric, raw in FIGURE_RE.findall(chunk["text"]):
            key = METRIC_KEYS[metric]
            figures.setdefault(chunk["borrower"], {})[key] = float(raw)
    return figures


def authorization_rate(figures):
    return 100.0 * figures["approved"] / figures["transactions"]


def chargeback_rate(figures):
    return 100.0 * figures["chargebacks"] / figures["transactions"]


def effective_cost_pct(figures):
    return 100.0 * figures["interchange_fees"] / figures["gross_volume"]


def _fmt(value):
    return f"{value:.2f}"


class PaymentsPlanner:
    def plan(self, question):
        lowered = question.lower()
        subtasks = []
        if any(w in lowered for w in ("authorization", "approved",
                                      "chargeback", "cost", "interchange",
                                      "volume", "transaction")):
            subtasks.append("numeric-lookup")
        if any(w in lowered for w in ("memo", "settlement", "fraud",
                                      "say", "why", "spike", "pattern")):
            subtasks.append("text-lookup")
        if any(w in lowered for w in ("rate", "ratio", "cost", "percent")):
            subtasks.append("compute-ratio")
        if any(w in lowered for w in ("threshold", "limit", "compliance",
                                      "within", "breach", "outside")):
            subtasks.append("threshold-check")
        if "threshold-check" in subtasks and "numeric-lookup" not in subtasks:
            # A threshold check needs the figures to compute the rates.
            subtasks.insert(0, "numeric-lookup")
        if not subtasks:
            subtasks.append("text-lookup")
        return {"question": question, "subtasks": subtasks,
                "borrower": find_merchant(question)}


class PaymentsAnalyst:
    """Compose the answer from the packed context only."""

    def answer(self, question, context, plan):
        lowered = question.lower()
        merchant = plan.get("borrower")
        chunks = context["chunks"]
        by_merchant = figures_from_payments_context(chunks)
        figures = by_merchant.get(merchant, {}) if merchant else {}
        citations = context["citations"]

        def cite(kind):
            for doc_id in citations:
                if doc_id.endswith(f"|{kind}"):
                    return doc_id
            return citations[0] if citations else "no-source"

        def missing(*metrics):
            return [m for m in metrics if m not in figures]

        if merchant and ("threshold" in lowered or "limit" in lowered
                         or "within" in lowered or "compliance" in lowered):
            if missing("approved", "transactions", "chargebacks"):
                return {"answer": "Insufficient evidence in the retrieved context to check thresholds.",
                        "citations": citations, "computed": {}}
            auth = authorization_rate(figures)
            cb = chargeback_rate(figures)
            auth_ok = auth >= MIN_AUTHORIZATION_RATE_PCT
            cb_ok = cb <= MAX_CHARGEBACK_RATE_PCT
            verdict = "within limits" if (auth_ok and cb_ok) else "outside limits"
            return {
                "answer": (
                    f"{merchant} is {verdict}: authorization rate "
                    f"{_fmt(auth)}% against a minimum of "
                    f"{MIN_AUTHORIZATION_RATE_PCT:.2f}%, chargeback rate "
                    f"{_fmt(cb)}% against a maximum of "
                    f"{MAX_CHARGEBACK_RATE_PCT:.2f}%."
                ),
                "citations": [cite("payments"), cite("thresholds")],
                "computed": {"authorization_rate_pct": auth,
                             "chargeback_rate_pct": cb,
                             "authorization_ok": auth_ok,
                             "chargeback_ok": cb_ok},
            }
        if merchant and "authorization" in lowered:
            if missing("approved", "transactions"):
                return {"answer": "Insufficient evidence in the retrieved context to compute authorization rate.",
                        "citations": citations, "computed": {}}
            rate = authorization_rate(figures)
            return {
                "answer": (
                    f"{merchant} authorization rate is {_fmt(rate)}% "
                    f"(approved {int(figures['approved'])} / "
                    f"{int(figures['transactions'])} transactions)."
                ),
                "citations": [cite("payments")],
                "computed": {"authorization_rate_pct": rate},
            }
        if merchant and "chargeback" in lowered and "threshold" not in lowered \
                and "limit" not in lowered and "within" not in lowered:
            if missing("chargebacks", "transactions"):
                return {"answer": "Insufficient evidence in the retrieved context to compute chargeback rate.",
                        "citations": citations, "computed": {}}
            rate = chargeback_rate(figures)
            return {
                "answer": (
                    f"{merchant} chargeback rate is {_fmt(rate)}% "
                    f"({int(figures['chargebacks'])} chargebacks / "
                    f"{int(figures['transactions'])} transactions)."
                ),
                "citations": [cite("payments")],
                "computed": {"chargeback_rate_pct": rate},
            }
        if merchant and ("effective" in lowered or "interchange" in lowered):
            if missing("interchange_fees", "gross_volume"):
                return {"answer": "Insufficient evidence in the retrieved context to compute effective cost.",
                        "citations": citations, "computed": {}}
            cost = effective_cost_pct(figures)
            return {
                "answer": (
                    f"{merchant} effective processing cost is {_fmt(cost)}% "
                    f"(interchange fees {figures['interchange_fees']:.2f} / "
                    f"gross volume {figures['gross_volume']:.2f} million dollars)."
                ),
                "citations": [cite("payments")],
                "computed": {"effective_cost_pct": cost},
            }
        if "highest authorization rate" in lowered:
            rates = {}
            for name, figs in by_merchant.items():
                if "approved" in figs and "transactions" in figs:
                    rates[name] = authorization_rate(figs)
            if not rates:
                return {"answer": "Insufficient evidence in the retrieved context to compare authorization rates.",
                        "citations": citations, "computed": {}}
            best = max(rates, key=rates.get)
            parts = ", ".join(f"{n} {_fmt(r)}%" for n, r in sorted(rates.items()))
            return {
                "answer": (
                    f"{best} has the highest authorization rate at "
                    f"{_fmt(rates[best])}% ({parts})."
                ),
                "citations": [d for d in citations if d.endswith("|payments")],
                "computed": {"authorization_rates_pct": rates},
            }
        if chunks:
            question_tokens = set(tokenize(question))
            if merchant:
                question_tokens -= set(tokenize(merchant))
            memo_chunks = [c for c in chunks if c["kind"] == "memo"] or chunks
            best = max(memo_chunks,
                       key=lambda c: len(set(tokenize(c["text"])) & question_tokens))
            return {"answer": best["text"], "citations": [best["doc_id"]],
                    "computed": {}}
        return {"answer": "No relevant evidence was retrieved.",
                "citations": [], "computed": {}}


class PaymentsValidator:
    """Re-check the answer against the packed context.

    Numbers in the answer must either appear verbatim in the context or
    be recomputable from the context figures (rates, cost). The analyst's
    own computed values are never trusted — they are recomputed here.
    Threshold verdicts are recomputed the same way.
    """

    NUMBER_RE = re.compile(r"\d+\.\d+|\d+")

    def validate(self, answer_text, context, computed, plan):
        findings = []
        chunks = context["chunks"]
        context_numbers = set()
        for chunk in chunks:
            for num in self.NUMBER_RE.findall(chunk["text"]):
                context_numbers.add(float(num))
        by_merchant = figures_from_payments_context(chunks)
        recomputed = set()
        for figs in by_merchant.values():
            if "approved" in figs and "transactions" in figs:
                recomputed.add(round(authorization_rate(figs), 2))
            if "chargebacks" in figs and "transactions" in figs:
                recomputed.add(round(chargeback_rate(figs), 2))
            if "interchange_fees" in figs and "gross_volume" in figs:
                recomputed.add(round(effective_cost_pct(figs), 2))
        recomputed.add(round(MAX_CHARGEBACK_RATE_PCT, 2))
        recomputed.add(round(MIN_AUTHORIZATION_RATE_PCT, 2))
        grounded = {round(v, 2) for v in context_numbers} | recomputed
        for raw in self.NUMBER_RE.findall(answer_text):
            if round(float(raw), 2) not in grounded:
                findings.append(
                    f"Ungrounded number {raw} in answer: not in context "
                    f"and not recomputable from it.")
        merchant = plan.get("borrower")
        if merchant and ("within limits" in answer_text
                         or "outside limits" in answer_text):
            figs = by_merchant.get(merchant, {})
            if "approved" in figs and "transactions" in figs \
                    and "chargebacks" in figs:
                auth = authorization_rate(figs)
                cb = chargeback_rate(figs)
                expected = "within limits" if (
                    auth >= MIN_AUTHORIZATION_RATE_PCT
                    and cb <= MAX_CHARGEBACK_RATE_PCT) else "outside limits"
                claimed = "within limits" if "within limits" in answer_text \
                    else "outside limits"
                if claimed != expected:
                    findings.append(
                        f"Threshold verdict wrong: answer says {claimed}, "
                        f"recomputed verdict is {expected}.")
        return {"verdict": "PASS" if not findings else "FAIL",
                "findings": findings}


def run_payments_question(question, docs=None, budget_chars=1200):
    """Plan -> retrieve -> context-engineer -> analyse -> validate."""
    docs = docs if docs is not None else build_payments_corpus()
    planner = PaymentsPlanner()
    analyst = PaymentsAnalyst()
    validator = PaymentsValidator()

    plan = planner.plan(question)
    index = TextIndex(docs)
    retrieved = []
    seen = set()
    for score, doc in index.score(question):
        if score <= 0:
            continue
        retrieved.append({"doc_id": doc["doc_id"], "borrower": doc["borrower"],
                          "kind": doc["kind"], "text": doc["text"],
                          "score": round(score, 4), "source": "text-search"})
        seen.add(doc["doc_id"])
        if len(retrieved) >= 3:
            break
    # Numeric facts are exact: pull the merchant's statement doc first so
    # the analyst can compute from retrieved evidence alone.
    merchant = plan.get("borrower")
    if merchant:
        statement = next((d for d in docs
                          if d["doc_id"] == f"{merchant}|payments"), None)
        if statement and statement["doc_id"] not in seen:
            retrieved.insert(0, {"doc_id": statement["doc_id"],
                                 "borrower": statement["borrower"],
                                 "kind": statement["kind"],
                                 "text": statement["text"],
                                 "score": 1.0, "source": "numeric-table"})
    elif any(w in question.lower() for w in ("highest", "lowest", "which",
                                             "compare")):
        # Comparison questions name no merchant: pull every merchant's
        # statement doc so the analyst can compare from evidence.
        for name in MERCHANTS:
            statement = next((d for d in docs
                              if d["doc_id"] == f"{name}|payments"), None)
            if statement and statement["doc_id"] not in seen:
                retrieved.insert(0, {"doc_id": statement["doc_id"],
                                     "borrower": statement["borrower"],
                                     "kind": statement["kind"],
                                     "text": statement["text"],
                                     "score": 1.0, "source": "numeric-table"})
                seen.add(statement["doc_id"])
    context = build_context(retrieved, budget_chars=budget_chars)
    result = analyst.answer(question, context, plan)
    check = validator.validate(result["answer"], context,
                               result["computed"], plan)
    return {
        "question": question,
        "plan": plan,
        "retrieved_doc_ids": [r["doc_id"] for r in retrieved],
        "context": context,
        "answer": result["answer"],
        "citations": result["citations"],
        "computed": result["computed"],
        "validation": check,
    }


def format_payments_report(result):
    lines = [
        f"Q: {result['question']}",
        f"Plan: {', '.join(result['plan']['subtasks'])}",
        f"Retrieved: {', '.join(result['retrieved_doc_ids'])}",
        f"Context: {result['context']['chars_used']} chars, "
        f"{len(result['context']['chunks'])} chunks, "
        f"truncated={result['context']['truncated']}",
        f"A: {result['answer']}",
        f"Citations: {', '.join(result['citations'])}",
        f"Validation: {result['validation']['verdict']}",
    ]
    for finding in result["validation"]["findings"]:
        lines.append(f"  Finding: {finding}")
    return "\n".join(lines)
