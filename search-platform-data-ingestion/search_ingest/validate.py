"""Data-quality validation for catalog rows.

Mirrors the checks a real ingestion pipeline runs before a row may become
a search document: schema, required fields, ranges, and category
membership. Bad rows are quarantined with their reasons, never dropped
silently and never allowed to poison the index.
"""

from .catalog import CATEGORIES

REQUIRED_FIELDS = ("sku", "title", "brand", "category", "price", "stock", "rating")


def validate_product(row):
    """Return a list of validation errors for one catalog row (empty = valid)."""
    errors = []
    if not isinstance(row, dict):
        return ["row is not an object"]
    for field in REQUIRED_FIELDS:
        if field not in row or row[field] is None or row[field] == "":
            errors.append(f"missing {field}")
    if errors:
        return errors
    if not isinstance(row["sku"], str) or not row["sku"].strip():
        errors.append("sku must be a non-empty string")
    if row["category"] not in CATEGORIES:
        errors.append(f"unknown category: {row['category']}")
    price = row["price"]
    if not isinstance(price, (int, float)) or isinstance(price, bool) or price <= 0:
        errors.append(f"price must be a positive number, got {price!r}")
    stock = row["stock"]
    if not isinstance(stock, int) or isinstance(stock, bool) or stock < 0:
        errors.append(f"stock must be a non-negative integer, got {stock!r}")
    rating = row["rating"]
    if not isinstance(rating, (int, float)) or isinstance(rating, bool):
        errors.append(f"rating must be a number, got {rating!r}")
    elif not 0 <= rating <= 5:
        errors.append(f"rating must be between 0 and 5, got {rating!r}")
    return errors


def cleanse(rows):
    """Split rows into (valid, quarantined); quarantined rows keep reasons."""
    valid, quarantined = [], []
    for row in rows:
        errors = validate_product(row)
        if errors:
            quarantined.append({"row": row, "errors": errors})
        else:
            valid.append(row)
    return valid, quarantined


def dedupe(rows):
    """Keep the last row per SKU (a re-sent feed row supersedes the earlier one).

    Returns (deduped_rows, duplicate_count).
    """
    seen = {}
    duplicates = 0
    for row in rows:
        if row["sku"] in seen:
            duplicates += 1
        seen[row["sku"]] = row
    return list(seen.values()), duplicates
