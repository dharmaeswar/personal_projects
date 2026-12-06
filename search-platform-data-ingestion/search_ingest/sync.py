"""Document synchronization: reconcile the source catalog against the index.

A search platform drifts when the index misses a product, keeps a deleted
one, or holds a stale version. `sync_report` compares the source of truth
(the validated catalog) with the live index and lists exactly what is
missing, stale, or orphaned, so the next sync run knows what to fix.
"""


def sync_report(source_products, index):
    """Compare source products with index contents.

    Returns {"missing": [skus in source but not index],
             "stale": [skus whose index updated_at is older than source],
             "orphaned": [skus in index but not in source]}.
    """
    source = {p["sku"]: p for p in source_products}
    missing = [sku for sku in source if sku not in index.docs]
    stale = [
        sku
        for sku, product in source.items()
        if sku in index.docs and index.docs[sku]["updated_at"] < product["updated_at"]
    ]
    orphaned = [sku for sku in index.docs if sku not in source]
    return {"missing": missing, "stale": stale, "orphaned": orphaned}
