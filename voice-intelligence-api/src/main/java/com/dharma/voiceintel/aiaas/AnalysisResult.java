package com.dharma.voiceintel.aiaas;

import java.util.List;

/** What the language-analysis step returns for one transcript. */
public record AnalysisResult(
        /** Sentiment, -1.0 (very negative) to 1.0 (very positive). */
        double sentimentScore,
        /** POSITIVE, NEGATIVE, or NEUTRAL. */
        String sentimentLabel,
        /** One-line summary: the first twelve words of the transcript. */
        String summary,
        /** Topics matched by keyword rules. */
        List<String> topics) {
}
