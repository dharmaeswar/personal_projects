package com.dharma.voiceintel.model;

/** Speech quality numbers measured (or simulated) for one processed call. */
public record QualityMetrics(
        /** Word error rate of the transcription against the reference script, 0.0 (perfect) to 1.0. */
        double wordErrorRate,
        /** Milliseconds from request to the first transcribed byte. */
        long latencyToFirstByteMs,
        /** 0.0-1.0 proxy for how natural the voice sounds, from codec and sample rate. */
        double voiceNaturalness,
        /** Words in the reference script the transcription was scored against. */
        int referenceWords,
        /** Words the recogniser got wrong (substituted, deleted, or inserted). */
        int errorWords) {
}
