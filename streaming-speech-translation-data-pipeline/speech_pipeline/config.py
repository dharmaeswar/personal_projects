"""Shared types and configuration for the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Language(str, Enum):
    EN = "en"
    ES = "es"
    DE = "de"
    FR = "fr"


# Small deterministic translation dictionaries used by the simulated LLM
# stage. Real systems call an LLM API; the simulation keeps the same
# request/response shape (prompt in, translated text out) with a fixed
# lexicon so results are reproducible.
TRANSLATION_LEXICON: dict[str, dict[str, str]] = {
    "es": {
        "hello": "hola", "good": "bueno", "morning": "manana",
        "thank": "gracias", "you": "tu", "please": "por favor",
        "world": "mundo", "today": "hoy", "weather": "clima",
        "train": "tren", "station": "estacion", "ticket": "boleto",
    },
    "de": {
        "hello": "hallo", "good": "gut", "morning": "morgen",
        "thank": "danke", "you": "du", "please": "bitte",
        "world": "welt", "today": "heute", "weather": "wetter",
        "train": "zug", "station": "bahnhof", "ticket": "fahrkarte",
    },
    "fr": {
        "hello": "bonjour", "good": "bon", "morning": "matin",
        "thank": "merci", "you": "tu", "please": "s'il vous plait",
        "world": "monde", "today": "aujourd'hui", "weather": "meteo",
        "train": "train", "station": "gare", "ticket": "billet",
    },
}

# Source sentences the synthetic ingest stage draws from, per language.
SOURCE_SENTENCES: dict[Language, list[str]] = {
    Language.EN: [
        "Hello, good morning. Thank you for calling today.",
        "The train leaves the station at nine o'clock.",
        "Please check the weather before you travel today.",
        "Good morning, your ticket is ready at the station.",
        "Thank you, please wait while we check the schedule.",
    ],
    Language.ES: [
        "Hola, buenos dias. Gracias por llamar hoy.",
        "El tren sale de la estacion a las nueve.",
        "Por favor, revisa el clima antes de viajar hoy.",
    ],
    Language.DE: [
        "Hallo, guten Morgen. Danke fur Ihren Anruf heute.",
        "Der Zug fahrt um neun Uhr vom Bahnhof ab.",
        "Bitte prufen Sie das Wetter vor Ihrer Reise heute.",
    ],
    Language.FR: [
        "Bonjour, bon matin. Merci de votre appel aujourd'hui.",
        "Le train part de la gare a neuf heures.",
        "Veuillez verifier la meteo avant de voyager aujourd'hui.",
    ],
}


@dataclass
class SpeechSegment:
    """One raw speech segment as ingested.

    ``audio`` is a placeholder for the audio payload: in production this
    is a pointer (object-store URI) to the waveform; here it is a
    deterministic byte string derived from the seed so hashing and
    reproducibility work without real audio files.
    """

    segment_id: str
    language: Language
    transcript: str
    duration_s: float
    audio: bytes = b""
    source: str = "synthetic-ingest"


@dataclass
class AlignedWord:
    word: str
    start_s: float
    end_s: float


@dataclass
class ProcessedSegment:
    """A segment after alignment, normalization, translation, and TTS."""

    segment_id: str
    source_language: Language
    target_language: Language
    source_text: str
    normalized_text: str
    translated_text: str
    alignment: list[AlignedWord] = field(default_factory=list)
    chunks: list[dict] = field(default_factory=list)
    tts_audio_bytes: int = 0
    tts_latency_ms: float = 0.0
    quality_score: float = 0.0
    quality_pass: bool = False
    rejection_reasons: list[str] = field(default_factory=list)


@dataclass
class PipelineConfig:
    """Tunable pipeline parameters (mirrors a production job config)."""

    seed: int = 42
    languages: tuple[Language, ...] = (Language.EN, Language.ES, Language.DE, Language.FR)
    target_language: Language = Language.EN
    segments_per_language: int = 5
    max_segment_s: float = 30.0
    min_segment_s: float = 1.0
    chunk_max_s: float = 10.0
    # Simulated LLM API limits.
    llm_max_requests_per_second: int = 10
    llm_batch_size: int = 4
    llm_max_retries: int = 3
    # Simulated GPU TTS pool.
    gpu_workers: int = 2
    gpu_batch_size: int = 4
    # Quality gates.
    min_quality_score: float = 0.70
    min_alignment_coverage: float = 0.80
    eval_fraction: float = 0.2
    mode: str = "batch"  # "batch" or "stream"
    stream_micro_batches: int = 2
