"""Elasticsearch-style search over published product configs.

Merchandising and product-creation tools need to find configs by
material, colourway, size run, or name without scanning every record.
This module builds a small inverted index (term -> product ids, with
term frequencies) over the latest *published* version of each product,
the way an Elasticsearch index would be fed from the config store.
Draft and review versions are never indexed: consuming web apps only
ever see published configs, so search must not leak unpublished work.

Queries are ANDed across terms, results are ranked by total term
frequency (ties broken by product id for determinism), and callers can
narrow to one module (e.g. only ``materials``) and read facet counts
of attribute values across the matching set.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from .models import ProductConfig

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(str(text).lower())


def _config_terms(config: ProductConfig, module: str | None = None) -> Counter:
    terms: Counter = Counter()
    terms.update(tokenize(config.product_id))
    terms.update(tokenize(config.name))
    for mod in config.modules:
        if module is not None and mod.name != module:
            continue
        terms.update(tokenize(mod.name))
        for attr in mod.attributes:
            terms.update(tokenize(attr.name))
            if attr.type in ("string", "enum"):
                terms.update(tokenize(attr.value))
    return terms


class ConfigSearchIndex:
    """Inverted index over the latest published config per product."""

    def __init__(self, configs: list[ProductConfig]):
        self._configs: dict[str, ProductConfig] = {}
        self._index: dict[str, dict[str, int]] = defaultdict(dict)
        for config in configs:
            if config.status != "published":
                continue
            current = self._configs.get(config.product_id)
            if current is not None and current.version >= config.version:
                continue
            if current is not None:
                self._remove(current)
            self._configs[config.product_id] = config
            for term, freq in _config_terms(config).items():
                self._index[term][config.product_id] = freq

    def _remove(self, config: ProductConfig) -> None:
        for term in _config_terms(config):
            postings = self._index.get(term, {})
            postings.pop(config.product_id, None)
            if not postings:
                self._index.pop(term, None)

    def search(
        self, query: str, module: str | None = None, limit: int = 20
    ) -> list[dict]:
        terms = tokenize(query)
        if not terms:
            return []
        candidates: set[str] | None = None
        for term in terms:
            hits = set(self._index.get(term, {}))
            candidates = hits if candidates is None else candidates & hits
            if not candidates:
                return []
        scored = []
        for product_id in candidates:
            config = self._configs[product_id]
            if module is not None:
                module_terms = _config_terms(config, module=module)
                if any(term not in module_terms for term in terms):
                    continue
                score = sum(module_terms[term] for term in terms)
            else:
                score = sum(self._index[term][product_id] for term in terms)
            scored.append((product_id, config, score))
        scored.sort(key=lambda item: (-item[2], item[0]))
        return [
            {
                "product_id": product_id,
                "name": config.name,
                "version": config.version,
                "score": score,
            }
            for product_id, config, score in scored[:limit]
        ]

    def facets(self, query: str) -> dict[str, dict[str, int]]:
        """Attribute-value counts across the products matching a query."""
        matched = {hit["product_id"] for hit in self.search(query, limit=10_000)}
        counts: dict[str, Counter] = defaultdict(Counter)
        for product_id in matched:
            for mod in self._configs[product_id].modules:
                for attr in mod.attributes:
                    if attr.type in ("string", "enum", "boolean"):
                        counts[f"{mod.name}.{attr.name}"][str(attr.value)] += 1
        return {key: dict(sorted(val.items())) for key, val in sorted(counts.items())}
