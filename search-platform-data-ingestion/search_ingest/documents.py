"""Search documents: the shape that gets indexed.

Each catalog product becomes one OpenSearch/Elasticsearch-style document.
`to_search_document` builds the document; `bulk_payload` renders the
`_bulk` API shape (action line + source line per document) that a real
indexer would POST. No cluster is contacted — the payload is the contract
the local index consumes.
"""

INDEX_NAME = "products"


def to_search_document(product):
    """Turn a validated catalog product into a search document."""
    return {
        "sku": product["sku"],
        "title": product["title"],
        "brand": product["brand"],
        "category": product["category"],
        "price": product["price"],
        "in_stock": product["stock"] > 0,
        "rating": product["rating"],
        "search_text": f"{product['title']} {product['brand']} {product['category']}".lower(),
        "updated_at": product["updated_at"],
    }


def bulk_payload(documents, index_name=INDEX_NAME):
    """Render documents as OpenSearch _bulk action/source pairs."""
    payload = []
    for doc in documents:
        payload.append({"index": {"_index": index_name, "_id": doc["sku"]}})
        payload.append(doc)
    return payload
