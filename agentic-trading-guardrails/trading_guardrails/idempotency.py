"""Idempotency: the same idempotency key must never execute twice.

A retried tool call with a key the service has already seen returns the
stored result (flagged as a replay) instead of placing a second order.
Keys are scoped to one account, so two accounts may reuse the same key.
"""

from dataclasses import dataclass


@dataclass
class StoredResult:
    key: str
    account_id: str
    result: dict


class IdempotencyStore:
    def __init__(self):
        self._store = {}  # (account_id, key) -> StoredResult

    def lookup(self, account_id, key):
        if not key:
            return None
        return self._store.get((account_id, key))

    def store(self, account_id, key, result):
        if not key:
            return
        self._store[(account_id, key)] = StoredResult(
            key=key, account_id=account_id, result=dict(result)
        )
