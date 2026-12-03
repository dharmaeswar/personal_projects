package com.dharma.voiceintel.dto;

import com.dharma.voiceintel.model.CallRecord;
import com.dharma.voiceintel.model.CallStatus;
import java.time.Instant;

/** Public shape of a call: identity, audio facts, pipeline status, and failure reason if any. */
public record CallResponse(
        String id,
        String from,
        String to,
        int durationSeconds,
        String language,
        String audioCodec,
        int sampleRateHz,
        CallStatus status,
        String failureReason,
        Instant createdAt,
        Instant processedAt) {

    public static CallResponse from(CallRecord call) {
        return new CallResponse(call.getId(), call.getFrom(), call.getTo(),
                call.getDurationSeconds(), call.getLanguage(), call.getAudioCodec(),
                call.getSampleRateHz(), call.getStatus(), call.getFailureReason(),
                call.getCreatedAt(), call.getProcessedAt());
    }
}
