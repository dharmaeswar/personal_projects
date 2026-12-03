package com.dharma.voiceintel.model;

import java.util.List;

/** The intelligence extracted from a call once transcription and analysis finish. */
public record Intelligence(
        /** Full transcript produced by the speech service. */
        String transcript,
        /** Sentiment of the call, -1.0 (very negative) to 1.0 (very positive). */
        double sentimentScore,
        /** POSITIVE, NEGATIVE, or NEUTRAL, from the sentiment score. */
        String sentimentLabel,
        /** One-line summary: the first twelve words of the transcript. */
        String summary,
        /** Topics matched by keyword rules, e.g. BILLING, SUPPORT, SCHEDULING. */
        List<String> topics,
        /** Quality numbers for the transcription and the audio behind it. */
        QualityMetrics quality) {
}
