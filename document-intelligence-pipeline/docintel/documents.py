"""Seeded synthetic visually-rich documents.

A document is a list of pages; a page is a list of layout blocks. Each
block carries the geometry and typography a layout detector reads
(bounding box, font size, bold) plus its text and its true label, which
is the ground truth the evaluation harness scores against.

All documents are synthetic and seeded. No real company filings, invoices
or reports are used, and nothing here is a claim about any real document.
"""

from __future__ import annotations

import random

BLOCK_TYPES = ("title", "heading", "paragraph", "table", "figure_caption", "footer")


class Block:
    """One visual element on a page."""

    def __init__(self, block_id, block_type, text, x0, y0, x1, y1,
                 font_size, bold=False, table=None):
        self.block_id = block_id
        self.block_type = block_type
        self.text = text
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.font_size = font_size
        self.bold = bold
        self.table = table  # list of rows (lists of cells) for table blocks

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def area(self):
        return self.width * self.height

    def to_dict(self):
        d = {"block_id": self.block_id, "type": self.block_type,
             "text": self.text, "bbox": [self.x0, self.y0, self.x1, self.y1],
             "font_size": self.font_size, "bold": self.bold}
        if self.table is not None:
            d["table"] = self.table
        return d


class Page:
    def __init__(self, page_number, blocks):
        self.page_number = page_number
        self.blocks = blocks

    def to_dict(self):
        return {"page_number": self.page_number,
                "blocks": [b.to_dict() for b in self.blocks]}


class Document:
    def __init__(self, doc_id, doc_type, title, pages, ground_truth):
        self.doc_id = doc_id
        self.doc_type = doc_type
        self.title = title
        self.pages = pages
        # ground_truth: {field: value} the extraction stage must recover
        self.ground_truth = ground_truth

    def page_count(self):
        return len(self.pages)

    def all_text(self):
        return "\n".join(b.text for p in self.pages for b in p.blocks)


# Seeded document templates: (doc_type, title, fields, table rows)
_TEMPLATES = [
    ("earnings_release",
     "Meridian Bancorp Reports Fourth Quarter 2025 Results",
     {"company": "Meridian Bancorp", "ticker": "MRB",
      "report_date": "2026-01-28", "revenue": "$4,218,000,000",
      "net_income": "$912,000,000", "eps": "$2.41",
      "period": "Q4 2025"},
     [["Metric", "Q4 2025", "Q4 2024"],
      ["Total revenue", "$4,218,000,000", "$3,940,000,000"],
      ["Net income", "$912,000,000", "$801,000,000"],
      ["Diluted EPS", "$2.41", "$2.09"]]),
    ("earnings_release",
     "Harbor Freight Lines Announces Third Quarter 2025 Earnings",
     {"company": "Harbor Freight Lines", "ticker": "HFL",
      "report_date": "2025-11-03", "revenue": "$1,104,500,000",
      "net_income": "$188,200,000", "eps": "$1.87",
      "period": "Q3 2025"},
     [["Metric", "Q3 2025", "Q3 2024"],
      ["Total revenue", "$1,104,500,000", "$1,021,300,000"],
      ["Net income", "$188,200,000", "$164,700,000"],
      ["Diluted EPS", "$1.87", "$1.62"]]),
    ("invoice",
     "Invoice INV-2026-00417 — Northwind Analytics Services",
     {"company": "Northwind Analytics", "ticker": "",
      "report_date": "2026-02-11", "revenue": "$48,750.00",
      "net_income": "", "eps": "",
      "period": "February 2026"},
     [["Description", "Quantity", "Amount"],
      ["Data platform subscription", "1", "$38,000.00"],
      ["Professional services", "25 hrs", "$10,750.00"],
      ["Total due", "", "$48,750.00"]]),
    ("research_note",
     "Sector Note: Regional Banks Face Margin Pressure in 2026",
     {"company": "Meridian Bancorp", "ticker": "MRB",
      "report_date": "2026-02-02", "revenue": "",
      "net_income": "", "eps": "",
      "period": "February 2026"},
     [["Bank", "Net interest margin", "Loan growth"],
      ["Meridian Bancorp", "3.12%", "4.8%"],
      ["Harbor Freight Lines", "2.94%", "3.1%"]]),
    ("filing_excerpt",
     "Form 10-K Excerpt — Atlas Industrial Group, Fiscal 2025",
     {"company": "Atlas Industrial Group", "ticker": "AIG",
      "report_date": "2026-02-20", "revenue": "$12,640,000,000",
      "net_income": "$1,305,000,000", "eps": "$4.02",
      "period": "FY 2025"},
     [["Segment", "FY 2025 revenue", "FY 2024 revenue"],
      ["Industrial automation", "$7,120,000,000", "$6,580,000,000"],
      ["Energy systems", "$5,520,000,000", "$5,010,000,000"]]),
]


def _build_page(doc_idx, page_number, template, rng):
    """Lay out one page of blocks with deterministic geometry."""
    _, title, fields, table = template
    blocks = []
    y = 60
    bid = 0

    def add(btype, text, height, font_size, bold=False, table_data=None,
            x0=72, x1=540):
        nonlocal y, bid
        blocks.append(Block(f"p{page_number}-b{bid}", btype, text,
                            x0, y, x1, y + height, font_size, bold,
                            table_data))
        bid += 1
        y += height + 14

    if page_number == 1:
        add("title", title, 34, 20, bold=True)
        add("paragraph",
            f"{fields['company']} ({fields['ticker']}) reported results for "
            f"{fields['period']} on {fields['report_date']}.", 28, 11)
        if fields["revenue"]:
            add("paragraph",
                f"Total revenue was {fields['revenue']} and net income was "
                f"{fields['net_income']}, or {fields['eps']} per diluted "
                f"share.", 28, 11)
        add("heading", "Financial summary", 20, 14, bold=True)
        add("table", " ".join(" | ".join(r) for r in table), 72, 10,
            table_data=table)
        add("figure_caption",
            "Figure 1: Quarterly revenue trend, 2024–2025 (USD millions).",
            16, 9)
    else:
        add("heading", "Management discussion", 20, 14, bold=True)
        add("paragraph",
            "Management attributed the result to loan growth and disciplined "
            "expense control, while noting margin pressure from higher "
            "funding costs.", 42, 11)
        add("paragraph",
            "The company expects continued investment in its data platform "
            "and document processing capabilities during the year.", 28, 11)
        add("figure_caption",
            "Figure 2: Segment revenue split by business line.", 16, 9)
    add("footer", f"Page {page_number} — {fields['company']} — Confidential",
        12, 8)
    return Page(page_number, blocks)


def generate_documents(seed=7, count=5):
    """Generate `count` seeded synthetic documents (2 pages each)."""
    rng = random.Random(seed)
    docs = []
    for i in range(count):
        template = _TEMPLATES[i % len(_TEMPLATES)]
        doc_type, title, fields, _ = template
        pages = [_build_page(i, p, template, rng) for p in (1, 2)]
        truth = {k: v for k, v in fields.items() if v}
        docs.append(Document(f"doc-{i + 1:02d}", doc_type, title, pages,
                            truth))
    return docs
