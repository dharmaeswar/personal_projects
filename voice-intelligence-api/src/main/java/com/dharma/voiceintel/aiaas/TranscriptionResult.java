package com.dharma.voiceintel.aiaas;

/** What a speech-to-text provider returns for one call. */
public record TranscriptionResult(
        /** Transcript words, in order. */
        String transcript,
        /** Word error rate against the reference script, 0.0 (perfect) to 1.0. */
        double wordErrorRate,
        /** Milliseconds from request to the first transcribed byte. */
        long latencyToFirstByteMs,
        /** Words in the reference script. */
        int referenceWords,
        /** Words the recogniser got wrong. */
        int errorWords) {
}
