"""Streaming speech translation data pipeline.

End-to-end pipeline that turns raw multilingual speech segments into
model-ready training and evaluation datasets for streaming speech-to-speech
and speech-to-text translation:

    ingest -> align -> normalize -> segment -> translate -> synthesize -> quality -> dataset

All audio and text are synthetic and seeded, so the pipeline runs locally
with no cluster, GPU, or external API. Every stage names the production
system it mirrors (Spark Structured Streaming, LLM APIs, GPU TTS workers),
and the simulated LLM / GPU stages model the real constraints the Apple
role calls out: rate limits, retries, batching, and GPU utilization.
"""

from .config import Language, PipelineConfig, SpeechSegment
from .pipeline import PipelineResult, run_pipeline

__all__ = [
    "Language",
    "PipelineConfig",
    "PipelineResult",
    "SpeechSegment",
    "run_pipeline",
]
