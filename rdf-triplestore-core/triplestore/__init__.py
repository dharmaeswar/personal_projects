"""RDF triple store core: permuted indexes, BGP queries, inference, shapes."""

from .inference import materialize, validate_shapes
from .query import estimate_pattern_rows, evaluate
from .store import TripleStore

__all__ = [
    "TripleStore",
    "estimate_pattern_rows",
    "evaluate",
    "materialize",
    "validate_shapes",
]
