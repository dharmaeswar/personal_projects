"""Text normalization stage (and inverse text normalization).

Mirrors the multilingual text-normalization step in a speech pipeline:
lower-casing, punctuation handling, expanding number words, and
normalizing language-specific forms before the text is used for training.
Inverse text normalization (ITN) restores written form (digits, casing,
punctuation) for the TTS / display path.
"""

from __future__ import annotations

import re

# Number words expanded by the normalizer, per language.
_NUMBER_WORDS: dict[str, dict[str, str]] = {
    "en": {"nine": "9", "one": "1", "two": "2", "three": "3"},
    "es": {"nueve": "9", "uno": "1", "dos": "2", "tres": "3"},
    "de": {"neun": "9", "eins": "1", "zwei": "2", "drei": "3"},
    "fr": {"neuf": "9", "un": "1", "deux": "2", "trois": "3"},
}

# Language-specific written forms restored by ITN.
_ITN: dict[str, dict[str, str]] = {
    "es": {"buenos dias": "Buenos días", "estacion": "estación"},
    "de": {"prufen": "prüfen", "fahrt": "fährt"},
    "fr": {"meteo": "météo", "verifier": "vérifier"},
}


def normalize_text(text: str, language: str) -> str:
    """Normalize spoken-form text to a canonical written form."""
    out = text.strip().lower()
    out = re.sub(r"[^\w\s'’\-]", " ", out)
    out = re.sub(r"\s+", " ", out).strip()
    numbers = _NUMBER_WORDS.get(language, {})
    out = " ".join(numbers.get(tok, tok) for tok in out.split())
    return out


def inverse_normalize_text(text: str, language: str) -> str:
    """Restore written form (accents, casing) for display / TTS input."""
    out = text.strip()
    for spoken, written in _ITN.get(language, {}).items():
        out = re.sub(rf"\b{re.escape(spoken)}\b", written, out, flags=re.IGNORECASE)
    if out:
        out = out[0].upper() + out[1:]
    if out and out[-1] not in ".!?":
        out += "."
    return out
