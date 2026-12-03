package com.dharma.voiceintel.aiaas;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.voiceintel.model.CallRecord;
import org.junit.jupiter.api.Test;

class SimulatedAiaasClientTest {

    private final SimulatedAiaasClient client = new SimulatedAiaasClient();

    private CallRecord call(String transcript) {
        return new CallRecord("CAtest1", "+17165550100", "+17165550101", 120,
                "en-US", "OPUS", 48000, transcript);
    }

    @Test
    void transcriptionKeepsMostReferenceWords() {
        TranscriptionResult result = client.transcribe(
                call("hello thank you for calling support how can I help you today"));
        assertTrue(result.wordErrorRate() >= 0.0 && result.wordErrorRate() <= 0.2,
                "WER should be small, was " + result.wordErrorRate());
        assertEquals(12, result.referenceWords());
        assertTrue(result.errorWords() >= 0);
    }

    @Test
    void transcriptionIsDeterministicForTheSameCall() {
        CallRecord c = call("please cancel my subscription and refund the last charge today");
        TranscriptionResult first = client.transcribe(c);
        TranscriptionResult second = client.transcribe(c);
        assertEquals(first.transcript(), second.transcript());
        assertEquals(first.wordErrorRate(), second.wordErrorRate());
        assertEquals(first.latencyToFirstByteMs(), second.latencyToFirstByteMs());
    }

    @Test
    void latencyToFirstByteStaysInBudget() {
        TranscriptionResult result = client.transcribe(
                call("I need to reschedule my appointment for tomorrow morning please"));
        assertTrue(result.latencyToFirstByteMs() >= 90 && result.latencyToFirstByteMs() <= 420,
                "latency was " + result.latencyToFirstByteMs());
    }

    @Test
    void positiveTranscriptScoresPositive() {
        AnalysisResult result = client.analyze("thank you this was excellent great help wonderful service");
        assertEquals("POSITIVE", result.sentimentLabel());
        assertTrue(result.sentimentScore() > 0);
    }

    @Test
    void negativeTranscriptScoresNegative() {
        AnalysisResult result = client.analyze("this is terrible broken and unacceptable I am frustrated");
        assertEquals("NEGATIVE", result.sentimentLabel());
        assertTrue(result.sentimentScore() < 0);
    }

    @Test
    void topicsMatchBillingAndSchedulingKeywords() {
        AnalysisResult result = client.analyze("I want a refund for the last charge and to reschedule my appointment");
        assertTrue(result.topics().contains("BILLING"), "topics: " + result.topics());
        assertTrue(result.topics().contains("SCHEDULING"), "topics: " + result.topics());
    }

    @Test
    void voiceNaturalnessRanksWidebandOpusHighest() {
        assertTrue(client.voiceNaturalness("OPUS", 48000) > client.voiceNaturalness("PCMU", 8000));
        assertTrue(client.voiceNaturalness("OPUS", 48000) <= 0.97);
        assertTrue(client.voiceNaturalness("PCMU", 8000) >= 0.70);
    }
}
