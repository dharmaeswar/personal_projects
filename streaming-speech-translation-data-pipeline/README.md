# Streaming Speech Translation Data Pipeline

An end-to-end data pipeline that turns raw multilingual speech segments
into model-ready training and evaluation datasets for streaming
speech-to-speech and speech-to-text translation — the core of Apple's
Senior Software Engineer, Streaming Speech Translation Data role
(200695212).

**All audio and text are synthetic and seeded (seed 42).** No real
speech, no real GPU, and no external LLM API are used. The pipeline runs
locally with the Python standard library only (pytest is the only dev
dependency). Every simulated stage names the production system it mirrors,
so the same code maps directly onto Spark, an LLM API, and a GPU TTS
fleet.

## Pipeline

```
ingest -> align -> normalize -> segment -> translate -> synthesize -> quality -> dataset
```

- **Ingest** (`speech_pipeline/ingest.py`) — raw multilingual segments
  (en/es/de/fr) with language tag, transcript, duration, and a
  deterministic audio stand-in; ingest-time validation with a
  dead-letter count for bad records.
- **Forced alignment** (`speech_pipeline/alignment.py`) — word-level
  timestamps inside each segment, with an alignment-coverage metric.
- **Text normalization** (`speech_pipeline/normalize.py`) — multilingual
  normalization (casing, punctuation, number-word expansion) plus
  inverse text normalization for the TTS/display path.
- **Segmentation** (`speech_pipeline/segment.py`) — splits long segments
  into ≤10 s chunks on word boundaries, so batch inference sees uniform
  inputs.
- **Translation** (`speech_pipeline/translate.py`) — simulated LLM API
  client with a token-bucket rate limiter, bounded retries with
  exponential backoff, and batching. A deterministic lexicon stands in
  for the model so runs are reproducible.
- **GPU TTS synthesis** (`speech_pipeline/tts.py`) — fixed pool of GPU
  workers that synthesize translated text in batches, reporting
  utilization, average latency, and throughput.
- **Data quality & observability** (`speech_pipeline/quality.py`) —
  per-segment quality score with a pass/fail gate and explicit rejection
  reasons (low alignment coverage, empty translation, missing TTS
  audio, too few words).
- **Dataset** (`speech_pipeline/dataset.py`) — deterministic train/eval
  split (80/20) written as JSONL, plus a manifest with the seed,
  record counts, and SHA-256 hashes for reproducibility.

## Modes

- **Batch** (default): whole corpus in per-language batches.
- **Stream**: micro-batches with a checkpoint (last processed segment
  id) recorded after each one, so a restart resumes instead of
  reprocessing — the Structured Streaming pattern.

## Run it

```bash
python run_pipeline.py --mode batch --out out
python run_pipeline.py --mode stream --segments-per-language 5 --out out
python -m pytest -q
```

## Example output (default run, 20 segments)

```
ingested=20 rejected-at-ingest=0
processed=20 passed-quality=20 pass-rate=1.0
mean-quality=1.0 rejections={}
llm-calls=20 llm-retries=0
gpu batches=8 utilization=0.5 avg-latency-ms=409.55 throughput=6.1/s
train=out/train.jsonl eval=out/eval.jsonl
manifest=out/manifest.json
```

## Tests

15 tests, all passing: ingest determinism and validation, alignment
coverage and word order, normalization and inverse normalization,
segmentation boundaries, LLM retry and rate limiting, GPU batching and
utilization, quality gates, and full batch/stream runs with a
reproducibility check (identical train/eval SHA-256 across runs).
