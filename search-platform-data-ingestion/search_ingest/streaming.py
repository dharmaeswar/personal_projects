"""Near-real-time event stream: consumer with offsets, commits, and DLQ.

Models the Pub/Sub / Kafka consumer pattern in plain Python: events are
polled in batches with offsets, a batch is only committed after every
event in it is applied, and an uncommitted batch is re-delivered
(at-least-once). Poison events go to the dead-letter queue with a reason
instead of stalling the stream. Applies price/stock updates, new products,
and deletes against the live index.
"""

from .documents import to_search_document
from .validate import validate_product


class EventConsumer:
    """In-memory event queue with offset tracking and commit semantics."""

    def __init__(self, events):
        self._events = list(events)
        self._next_offset = 0
        self._committed_offset = 0

    def poll(self, batch_size=5):
        """Return the next uncommitted batch of (offset, event) pairs."""
        batch = []
        offset = self._next_offset
        while offset < len(self._events) and len(batch) < batch_size:
            batch.append((offset, self._events[offset]))
            offset += 1
        return batch

    def commit(self, offset):
        """Mark all events up to and including offset as processed."""
        self._committed_offset = max(self._committed_offset, offset + 1)
        self._next_offset = self._committed_offset

    def reset_to_committed(self):
        """Re-deliver from the last committed offset (at-least-once)."""
        self._next_offset = self._committed_offset

    @property
    def committed_offset(self):
        return self._committed_offset

    @property
    def pending(self):
        return len(self._events) - self._committed_offset


def apply_event(index, event):
    """Apply one stream event to the index.

    Returns (status, detail): status is "applied", "quarantined" (poison
    event, goes to the DLQ), or "skipped" (event for an unknown SKU).
    """
    event_type = event.get("type")
    if event_type == "price_update":
        sku, price = event.get("sku"), event.get("price")
        if not sku or not isinstance(price, (int, float)) or price <= 0:
            return "quarantined", f"bad price_update event: {event!r}"
        doc = index.docs.get(sku)
        if doc is None:
            return "skipped", f"price_update for unknown sku {sku}"
        updated = dict(doc, price=price, updated_at=event.get("updated_at", doc["updated_at"]))
        index.index_document(updated)
        return "applied", f"price {sku} -> {price}"
    if event_type == "stock_update":
        sku, stock = event.get("sku"), event.get("stock")
        if not sku or not isinstance(stock, int) or stock < 0:
            return "quarantined", f"bad stock_update event: {event!r}"
        doc = index.docs.get(sku)
        if doc is None:
            return "skipped", f"stock_update for unknown sku {sku}"
        updated = dict(doc, in_stock=stock > 0, updated_at=event.get("updated_at", doc["updated_at"]))
        index.index_document(updated)
        return "applied", f"stock {sku} -> {stock}"
    if event_type == "new_product":
        product = event.get("product")
        errors = validate_product(product) if isinstance(product, dict) else ["product missing"]
        if errors:
            return "quarantined", f"invalid new_product: {errors}"
        index.index_document(to_search_document(product))
        return "applied", f"new product {product['sku']}"
    if event_type == "delete_product":
        sku = event.get("sku")
        if not sku:
            return "quarantined", f"bad delete_product event: {event!r}"
        return ("applied", f"deleted {sku}") if index.delete(sku) else ("skipped", f"delete for unknown sku {sku}")
    return "quarantined", f"unknown event type: {event_type!r}"


def process_stream(consumer, index, batch_size=5):
    """Drain the consumer, committing each fully-applied batch.

    Returns a summary dict with applied / skipped counts and the DLQ.
    """
    applied, skipped, dead_letter = 0, [], []
    while consumer.pending > 0:
        batch = consumer.poll(batch_size)
        batch_ok = True
        for offset, event in batch:
            status, detail = apply_event(index, event)
            if status == "applied":
                applied += 1
            elif status == "skipped":
                skipped.append(detail)
            else:
                dead_letter.append({"offset": offset, "event": event, "reason": detail})
                batch_ok = False
        if batch_ok:
            consumer.commit(batch[-1][0])
        else:
            # Poison event in the batch: quarantine it, then commit past it
            # so the stream is not stuck forever; the DLQ keeps the record.
            consumer.commit(batch[-1][0])
    return {"applied": applied, "skipped": skipped, "dead_letter": dead_letter}
