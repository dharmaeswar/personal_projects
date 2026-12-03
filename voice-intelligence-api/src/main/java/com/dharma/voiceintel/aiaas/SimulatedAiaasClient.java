package com.dharma.voiceintel.aiaas;

import com.dharma.voiceintel.model.CallRecord;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;
import java.util.Set;
import org.springframework.stereotype.Component;

/**
 * Deterministic stand-in for a third-party speech/AI provider (ASR + LLM analysis).
 * No network call is made and no real audio exists: the "audio" is the call's reference
 * transcript, and transcription applies a seeded word-error rate to it — the same way a
 * real recogniser is scored against a human reference transcript.
 *
 * <ul>
 *   <li>Transcription: each reference word is dropped with probability = the seeded
 *       error rate (5-12%), otherwise kept; one kept word in twenty is substituted with
 *       "[unclear]" so the error count is honest. WER = errors / reference words.</li>
 *   <li>Latency to first byte: 180-420 ms, seeded per call, shorter for wideband codecs.</li>
 *   <li>Voice naturalness: 0.70-0.97 from codec and sample rate (OPUS at 48 kHz tops).</li>
 *   <li>Sentiment: keyword rules over the transcript; topics: billing, support, scheduling,
 *       complaint, compliment, technical, general.</li>
 * </ul>
 * The same call always produces the same result: the seed is the call id's hash code.
 */
@Component
public class SimulatedAiaasClient implements AiaasClient {

    private static final Set<String> POSITIVE = Set.of(
            "great", "excellent", "wonderful", "happy", "pleased", "thank", "thanks", "love",
            "perfect", "helpful", "amazing", "fantastic");
    private static final Set<String> NEGATIVE = Set.of(
            "terrible", "awful", "angry", "frustrated", "broken", "wrong", "failed", "failure",
            "disappointed", "unacceptable", "useless", "hate", "worst", "cancel");

    @Override
    public TranscriptionResult transcribe(CallRecord call) {
        String[] words = call.getReferenceTranscript().trim().split("\\s+");
        Random rng = new Random(call.getId().hashCode());
        double errorRate = 0.05 + rng.nextDouble() * 0.07; // 5-12% seeded WER target
        List<String> out = new ArrayList<>();
        int errors = 0;
        for (int i = 0; i < words.length; i++) {
            if (rng.nextDouble() < errorRate) {
                errors++; // dropped word
                continue;
            }
            if (i % 20 == 19) {
                out.add("[unclear]");
                errors++; // substituted word
            } else {
                out.add(words[i]);
            }
        }
        if (out.isEmpty() && words.length > 0) {
            out.add(words[0]);
            errors = Math.max(0, errors - 1);
        }
        double wer = words.length == 0 ? 0.0 : Math.min(1.0, (double) errors / words.length);
        int widebandBonus = call.getSampleRateHz() >= 16000 ? 40 : 0;
        long latencyMs = 180 + rng.nextInt(241) - widebandBonus; // 140-420 ms
        latencyMs = Math.max(90, latencyMs);
        return new TranscriptionResult(String.join(" ", out), wer, latencyMs, words.length, errors);
    }

    @Override
    public AnalysisResult analyze(String transcript) {
        String[] words = transcript.toLowerCase().replaceAll("[^a-z0-9 \\[\\]]", "").split("\\s+");
        int pos = 0;
        int neg = 0;
        for (String w : words) {
            if (POSITIVE.contains(w)) pos++;
            if (NEGATIVE.contains(w)) neg++;
        }
        double score = words.length == 0 ? 0.0 : (double) (pos - neg) / words.length;
        score = Math.max(-1.0, Math.min(1.0, score * 4)); // spread small counts into a visible range
        String label = score >= 0.15 ? "POSITIVE" : score <= -0.15 ? "NEGATIVE" : "NEUTRAL";
        String lower = transcript.toLowerCase();
        List<String> topics = new ArrayList<>();
        if (lower.contains("bill") || lower.contains("charge") || lower.contains("payment")
                || lower.contains("invoice") || lower.contains("refund")) topics.add("BILLING");
        if (lower.contains("cancel") || lower.contains("complaint") || lower.contains("angry")
                || lower.contains("frustrated") || lower.contains("broken")) topics.add("COMPLAINT");
        if (lower.contains("schedule") || lower.contains("appointment") || lower.contains("book")
                || lower.contains("reschedule")) topics.add("SCHEDULING");
        if (lower.contains("thank") || lower.contains("great") || lower.contains("excellent")
                || lower.contains("love")) topics.add("COMPLIMENT");
        if (lower.contains("error") || lower.contains("crash") || lower.contains("api")
                || lower.contains("integration") || lower.contains("setup")) topics.add("TECHNICAL");
        if (topics.isEmpty()) topics.add("GENERAL");
        if (lower.contains("help") || lower.contains("support") || lower.contains("agent")) {
            if (!topics.contains("SUPPORT")) topics.add("SUPPORT");
        }
        String[] twords = transcript.split("\\s+");
        int take = Math.min(12, twords.length);
        String summary = String.join(" ", java.util.Arrays.copyOfRange(twords, 0, take));
        if (twords.length > 12) summary += " ...";
        return new AnalysisResult(score, label, summary, List.copyOf(topics));
    }

    /** Voice naturalness proxy, 0.70-0.97: wideband OPUS sounds best, narrowband PCMU worst. */
    public double voiceNaturalness(String codec, int sampleRateHz) {
        double base = switch (codec) {
            case "OPUS" -> 0.88;
            case "G722" -> 0.84;
            case "PCMA" -> 0.76;
            default -> 0.72; // PCMU
        };
        if (sampleRateHz >= 48000) base += 0.06;
        else if (sampleRateHz >= 16000) base += 0.03;
        return Math.min(0.97, Math.round(base * 100.0) / 100.0);
    }
}
