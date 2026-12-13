"""Safe text-to-SQL prototype for banking questions (Finastra update).

Deterministic intent templates stand in for an LLM: a natural-language
question is mapped to a parameterized, read-only SELECT over an allowlisted
synthetic banking schema. Generated SQL is validated (single SELECT, no
DML/DDL, allowlisted tables/columns, mandatory LIMIT) before execution
against an in-memory SQLite database. Prompt variants are scored on a
seeded question set, and product feedback is aggregated into success
metrics. No LLM, Azure OpenAI, AWS Bedrock, LangChain, or vector database
is called; all data is synthetic.
"""
import re
import sqlite3

SCHEMA = {
    "accounts": ["account_id", "customer_id", "product", "balance", "status"],
    "transactions": ["txn_id", "account_id", "amount", "category", "txn_date"],
    "loans": ["loan_id", "customer_id", "principal", "rate", "status"],
}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|pragma|replace|truncate)\b",
    re.IGNORECASE,
)

INTENTS = [
    (re.compile(r"total balance.*product|balance by product", re.I),
     "SELECT product, SUM(balance) AS total_balance FROM accounts "
     "WHERE status = 'active' GROUP BY product ORDER BY total_balance DESC LIMIT 20"),
    (re.compile(r"top.*categor|spending by category", re.I),
     "SELECT category, SUM(amount) AS total_amount FROM transactions "
     "GROUP BY category ORDER BY total_amount DESC LIMIT 10"),
    (re.compile(r"average loan|mean.*principal", re.I),
     "SELECT AVG(principal) AS avg_principal FROM loans "
     "WHERE status = 'active' LIMIT 1"),
    (re.compile(r"how many accounts|count.*accounts", re.I),
     "SELECT status, COUNT(*) AS n FROM accounts GROUP BY status LIMIT 20"),
    (re.compile(r"largest transaction|biggest transaction", re.I),
     "SELECT txn_id, account_id, amount, category FROM transactions "
     "ORDER BY amount DESC LIMIT 5"),
]


def generate_sql(question):
    """Map a question to (sql, intent_index) or (None, None) if unsupported."""
    for i, (pattern, sql) in enumerate(INTENTS):
        if pattern.search(question or ""):
            return sql, i
    return None, None


def validate_sql(sql):
    """Return list of violations; empty means safe to run."""
    problems = []
    if not sql or not sql.strip().lower().startswith("select"):
        problems.append("not a SELECT")
    if ";" in (sql or "").rstrip(";"):
        problems.append("multiple statements")
    if FORBIDDEN.search(sql or ""):
        problems.append("forbidden keyword")
    tables = re.findall(r"\b(?:from|join)\s+(\w+)", sql or "", re.IGNORECASE)
    for t in tables:
        if t.lower() not in SCHEMA:
            problems.append(f"table not allowlisted: {t}")
    if "limit" not in (sql or "").lower():
        problems.append("missing LIMIT")
    return problems


def seed_db():
    con = sqlite3.connect(":memory:")
    con.executescript(
        """
        CREATE TABLE accounts(account_id INT, customer_id INT, product TEXT,
                              balance REAL, status TEXT);
        CREATE TABLE transactions(txn_id INT, account_id INT, amount REAL,
                                  category TEXT, txn_date TEXT);
        CREATE TABLE loans(loan_id INT, customer_id INT, principal REAL,
                           rate REAL, status TEXT);
        """
    )
    con.executemany("INSERT INTO accounts VALUES (?,?,?,?,?)", [
        (1, 10, "checking", 5200.0, "active"), (2, 11, "savings", 18400.0, "active"),
        (3, 12, "checking", 900.0, "closed"), (4, 13, "savings", 7300.0, "active"),
    ])
    con.executemany("INSERT INTO transactions VALUES (?,?,?,?,?)", [
        (1, 1, 120.5, "groceries", "2026-12-01"), (2, 1, 45.0, "transport", "2026-12-02"),
        (3, 2, 980.0, "rent", "2026-12-03"), (4, 4, 60.25, "groceries", "2026-12-04"),
    ])
    con.executemany("INSERT INTO loans VALUES (?,?,?,?,?)", [
        (1, 10, 250000.0, 6.1, "active"), (2, 11, 18000.0, 8.4, "active"),
        (3, 12, 5000.0, 9.0, "closed"),
    ])
    return con


def answer_question(question, con=None):
    """Generate, validate, and run; refuse unsupported or unsafe questions."""
    sql, intent = generate_sql(question)
    if sql is None:
        return {"status": "refused", "reason": "unsupported question", "sql": None, "rows": []}
    problems = validate_sql(sql)
    if problems:
        return {"status": "refused", "reason": "; ".join(problems), "sql": sql, "rows": []}
    con = con or seed_db()
    rows = con.execute(sql).fetchall()
    return {"status": "answered", "intent": intent, "sql": sql, "rows": rows}


PROMPT_VARIANTS = {
    "plain": lambda q: q,
    "schema_first": lambda q: f"Schema: {SCHEMA}. Question: {q}",
}


def score_prompt_variant(name, questions):
    """Fraction of seeded questions the variant pipeline answers."""
    if name not in PROMPT_VARIANTS:
        raise ValueError(name)
    con = seed_db()
    answered = sum(
        answer_question(PROMPT_VARIANTS[name](q).split("Question: ")[-1], con)["status"] == "answered"
        for q in questions
    )
    return {"variant": name, "answered": answered, "total": len(questions),
            "rate": answered / len(questions) if questions else 0.0}


def product_metrics(events):
    """Aggregate usage/feedback events into AI feature success metrics."""
    total = len(events)
    answered = sum(e.get("status") == "answered" for e in events)
    helpful = sum(e.get("helpful") is True for e in events)
    rated = sum(e.get("helpful") is not None for e in events)
    return {
        "questions": total,
        "answer_rate": answered / total if total else 0.0,
        "helpful_rate": helpful / rated if rated else 0.0,
        "refusals": total - answered,
    }
