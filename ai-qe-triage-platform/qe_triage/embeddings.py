"""Deterministic hashed embeddings.

A stand-in for a real embedding model: each token is hashed into a fixed
dimension and the resulting vector is L2-normalized, so identical texts
embed identically and similar texts (shared tokens) score high on cosine
similarity. No model download, no network, no API call.

A real embedding model (for example a sentence-transformer or an LLM
embeddings endpoint) plugs into the same ``embed(text)`` interface: it
must return a list of floats of length ``DIM``.
"""

import hashlib
import math
import re

DIM = 1024

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize(text):
    """Lowercase alphanumeric tokens; empty/None text gives []."""
    if not text:
        return []
    return _TOKEN_RE.findall(text.lower())


def _token_index(token):
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % DIM


def embed(text):
    """Return a DIM-length L2-normalized embedding for ``text``.

    Bag-of-hashed-tokens: each token adds 1.0 at its hashed index, then
    the vector is normalized to unit length. Empty text gives the zero
    vector. Deterministic across runs and processes.
    """
    vector = [0.0] * DIM
    for token in tokenize(text):
        vector[_token_index(token)] += 1.0
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return vector
    return [v / norm for v in vector]


def cosine(a, b):
    """Cosine similarity of two equal-length vectors (0.0 when either is zero)."""
    if len(a) != len(b):
        raise ValueError("vectors must have the same length")
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
