"""Enterprise data-product publishing (added Dec 2026).

Local, standard-library model of a Data Office publishing flow: ingest
flat files (CSV / TSV) and API-shaped JSON records, validate them with a
declarative expectation suite (Great-Expectations-style checks, implemented
here directly -- this project does not use or claim that library), partition
and bucket the accepted rows for downstream SQL analytics, keep datasets
segregated by data policy, and emit lineage plus SLA/observability metrics
for every published data product.

All data is synthetic. No real firm, client, or market data is used, and
nothing here ran in production.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field


def ingest_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def ingest_tsv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text), delimiter="\t"))


def ingest_api_pages(pages: list[list[dict]]) -> list[dict]:
    """Flatten paginated API responses into one record list."""
    return [row for page in pages for row in page]


@dataclass
class Expectation:
    """One declarative data-quality expectation over a column."""

    column: str
    kind: str  # not_null | unique | in_set | between | regex_free_nonempty
    values: tuple = ()
    low: float | None = None
    high: float | None = None

    def check(self, rows: list[dict]) -> dict:
        vals = [r.get(self.column) for r in rows]
        if self.kind == "not_null":
            bad = sum(1 for v in vals if v in (None, ""))
        elif self.kind == "unique":
            seen, bad = set(), 0
            for v in vals:
                if v in seen:
                    bad += 1
                seen.add(v)
        elif self.kind == "in_set":
            bad = sum(1 for v in vals if v not in self.values)
        elif self.kind == "between":
            bad = 0
            for v in vals:
                try:
                    x = float(v)
                except (TypeError, ValueError):
                    bad += 1
                    continue
                if (self.low is not None and x < self.low) or (
                    self.high is not None and x > self.high
                ):
                    bad += 1
        else:
            raise ValueError(f"unknown expectation kind: {self.kind}")
        return {
            "column": self.column,
            "kind": self.kind,
            "checked": len(rows),
            "failures": bad,
            "passed": bad == 0,
        }


@dataclass
class DataProduct:
    name: str
    policy: str  # segregation label, e.g. "public-internal" / "restricted"
    partition_key: str
    bucket_key: str
    buckets: int = 8
    expectations: list[Expectation] = field(default_factory=list)


def partition_and_bucket(rows: list[dict], product: DataProduct) -> dict:
    """Group rows by partition value, then hash-bucket within a partition.

    Mirrors the layout a SQL analytics layer prunes on: partition first
    (usually a date), bucket second (usually a high-cardinality id).
    """
    layout: dict[str, dict[int, list[dict]]] = {}
    for row in rows:
        part = str(row.get(product.partition_key, "unknown"))
        digest = hashlib.sha256(
            str(row.get(product.bucket_key, "")).encode()
        ).hexdigest()
        bucket = int(digest[:8], 16) % product.buckets
        layout.setdefault(part, {}).setdefault(bucket, []).append(row)
    return layout


def publish(rows: list[dict], product: DataProduct, source: str,
            sla_hours: float, age_hours: float) -> dict:
    """Validate, lay out, and report one data product publication.

    Publication is blocked (published=False) when any expectation fails or
    the data is older than its SLA; the report still carries full lineage
    and observability metrics so the failure is diagnosable.
    """
    results = [e.check(rows) for e in product.expectations]
    layout = partition_and_bucket(rows, product)
    sla_met = age_hours <= sla_hours
    passed = all(r["passed"] for r in results)
    return {
        "product": product.name,
        "policy": product.policy,
        "published": bool(passed and sla_met),
        "rows": len(rows),
        "partitions": {p: sum(len(b) for b in bs.values())
                       for p, bs in sorted(layout.items())},
        "buckets_used": sum(len(bs) for bs in layout.values()),
        "expectations": results,
        "sla": {"sla_hours": sla_hours, "age_hours": age_hours, "met": sla_met},
        "lineage": {
            "source": source,
            "product": product.name,
            "policy": product.policy,
            "partition_key": product.partition_key,
            "bucket_key": product.bucket_key,
            "buckets": product.buckets,
        },
    }


def segregate(publications: list[dict]) -> dict[str, list[str]]:
    """Group published products by policy label; restricted stays separate."""
    out: dict[str, list[str]] = {}
    for pub in publications:
        if pub["published"]:
            out.setdefault(pub["policy"], []).append(pub["product"])
    return out


def demo() -> dict:
    csv_text = (
        "security_id,as_of_date,asset_class,price\n"
        "SEC-1,2026-12-09,equity,101.5\n"
        "SEC-2,2026-12-09,fixed_income,99.25\n"
        "SEC-3,2026-12-10,equity,55.0\n"
    )
    tsv_text = "account_id\tas_of_date\tcurrency\nACC-1\t2026-12-10\tUSD\n"
    api_pages = [[{"security_id": "SEC-4", "as_of_date": "2026-12-10",
                   "asset_class": "fx", "price": 1.08}]]
    prices = ingest_csv(csv_text) + [
        {**r, "price": str(r["price"])} for r in ingest_api_pages(api_pages)
    ]
    accounts = ingest_tsv(tsv_text)
    price_product = DataProduct(
        name="security-prices",
        policy="public-internal",
        partition_key="as_of_date",
        bucket_key="security_id",
        expectations=[
            Expectation("security_id", "unique"),
            Expectation("price", "between", low=0.0),
            Expectation("asset_class", "in_set",
                        values=("equity", "fixed_income", "fx")),
        ],
    )
    account_product = DataProduct(
        name="client-accounts",
        policy="restricted",
        partition_key="as_of_date",
        bucket_key="account_id",
        expectations=[Expectation("account_id", "not_null")],
    )
    pubs = [
        publish(prices, price_product, "csv+api", sla_hours=24, age_hours=6),
        publish(accounts, account_product, "tsv", sla_hours=24, age_hours=6),
    ]
    return {"publications": pubs, "segregated": segregate(pubs)}


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
