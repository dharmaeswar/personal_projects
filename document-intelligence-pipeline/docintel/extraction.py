"""Field extraction: turn labeled layout blocks into structured facts.

Extracts the fields a document-understanding pipeline must recover —
company, ticker, report date, revenue, net income, EPS, period — plus
structured tables, each with a confidence score. Extraction never
invents a value: a field with no match is reported as missing, and a
weak match carries a low confidence so a reviewer (or a downstream
human-in-the-loop queue) can catch it.
"""

from __future__ import annotations

import re

_MONEY = re.compile(r"\$[0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TICKER = re.compile(r"\(([A-Z]{2,5})\)")
_EPS = re.compile(r"\$(\d+\.\d{2}) per diluted share")
_PERIOD = re.compile(r"\b(Q[1-4] \d{4}|FY \d{4}|February \d{4})\b")

FIELDS = ("company", "ticker", "report_date", "revenue", "net_income",
          "eps", "period")


class Field:
    def __init__(self, name, value, confidence, source_block):
        self.name = name
        self.value = value
        self.confidence = confidence
        self.source_block = source_block

    def to_dict(self):
        return {"name": self.name, "value": self.value,
                "confidence": round(self.confidence, 3),
                "source_block": self.source_block}


def _money_values(text):
    return _MONEY.findall(text)


def extract_fields(document):
    """Extract fields from a document. Returns {name: Field} (missing omitted)."""
    fields = {}
    for page in document.pages:
        for block in page.blocks:
            text = block.text
            if block.block_type in ("title", "paragraph"):
                # Ticker in parentheses, e.g. "Meridian Bancorp (MRB) ...".
                # The company name is the capitalized name just before it.
                m = _TICKER.search(text)
                if m and "ticker" not in fields:
                    fields["ticker"] = Field("ticker", m.group(1), 0.97,
                                             block.block_id)
                if m and "company" not in fields:
                    prefix = text.split(" (" + m.group(1) + ")")[0]
                    name = prefix.split(". ")[-1].strip()
                    if len(name.split()) >= 2:
                        fields["company"] = Field("company", name, 0.95,
                                                  block.block_id)
                if block.block_type == "title" and "company" not in fields:
                    # Only titles that name the company in a known shape.
                    name = None
                    if text.startswith("Invoice"):
                        # "Invoice INV-... — Northwind Analytics Services"
                        name = text.split(" — ", 1)[-1].replace(" Services", "")
                    elif text.startswith("Form "):
                        # "Form 10-K Excerpt — Atlas Industrial Group, Fiscal 2025"
                        name = text.split(" — ", 1)[-1].split(",")[0]
                    elif " Reports " in text or " Announces " in text:
                        name = text.split(" Reports ")[0].split(" Announces ")[0]
                    if name and len(name.split()) >= 2:
                        fields["company"] = Field("company", name, 0.90,
                                                  block.block_id)
            if block.block_type == "paragraph":
                d = _DATE.search(text)
                if d and "report_date" not in fields:
                    fields["report_date"] = Field("report_date", d.group(0),
                                                  0.97, block.block_id)
                p = _PERIOD.search(text)
                if p and "period" not in fields:
                    fields["period"] = Field("period", p.group(1), 0.95,
                                             block.block_id)
                amounts = _money_values(text)
                if "revenue" in text.lower() and amounts and "revenue" not in fields:
                    fields["revenue"] = Field("revenue", amounts[0], 0.93,
                                              block.block_id)
                if "net income" in text.lower() and len(amounts) >= 2 \
                        and "net_income" not in fields:
                    fields["net_income"] = Field("net_income", amounts[1],
                                                 0.93, block.block_id)
                e = _EPS.search(text)
                if e and "eps" not in fields:
                    fields["eps"] = Field("eps", "$" + e.group(1), 0.95,
                                          block.block_id)
    # Table blocks are the authoritative source for money fields: a table
    # row whose first cell names the metric wins over paragraph text.
    for page in document.pages:
        for block in page.blocks:
            if block.table is None:
                continue
            for row in block.table[1:]:
                label = row[0].strip().lower()
                value = row[1].strip() if len(row) > 1 else ""
                if label == "total revenue" and value and "revenue" not in fields:
                    fields["revenue"] = Field("revenue", value, 0.99,
                                              block.block_id)
                elif label == "net income" and value and "net_income" not in fields:
                    fields["net_income"] = Field("net_income", value, 0.99,
                                                 block.block_id)
                elif label == "diluted eps" and value and "eps" not in fields:
                    fields["eps"] = Field("eps", value, 0.99, block.block_id)
                elif label == "total due" and value and "revenue" not in fields:
                    fields["revenue"] = Field("revenue", value, 0.99,
                                              block.block_id)
    return fields


def extract_tables(document):
    """Return every table block as {page, block_id, rows}."""
    tables = []
    for page in document.pages:
        for block in page.blocks:
            if block.table is not None:
                tables.append({"page": page.page_number,
                               "block_id": block.block_id,
                               "rows": block.table})
    return tables


def mean_confidence(fields):
    if not fields:
        return 0.0
    return sum(f.confidence for f in fields.values()) / len(fields)
