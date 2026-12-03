package com.dharma.voiceintel.aiaas;

import com.dharma.voiceintel.model.CallRecord;

/**
 * The AI service the pipeline integrates with: speech-to-text for the call audio, then
 * language analysis of the transcript. A real deployment points this at a provider such as
 * Deepgram, Google Speech-to-Text, or an in-house model; the demo implementation is
 * {@link SimulatedAiaasClient}, which stands in for the provider with deterministic,
 * seeded behaviour so every run is reproducible.
 */
public interface AiaasClient {
    TranscriptionResult transcribe(CallRecord call);
    AnalysisResult analyze(String transcript);
}
