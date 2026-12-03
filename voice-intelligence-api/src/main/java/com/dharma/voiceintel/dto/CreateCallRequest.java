package com.dharma.voiceintel.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/** Ingest request for one call. The reference transcript is the scripted words the caller
 * said; the demo ASR is scored against it the way a real recogniser is scored against a
 * human reference transcript. No real audio is uploaded or stored. */
public record CreateCallRequest(
        @NotBlank(message = "from is required")
        @Pattern(regexp = "^\\+\\d{7,15}$", message = "from must be E.164, e.g. +17165550100")
        String from,

        @NotBlank(message = "to is required")
        @Pattern(regexp = "^\\+\\d{7,15}$", message = "to must be E.164, e.g. +17165550100")
        String to,

        @Min(value = 1, message = "durationSeconds must be at least 1")
        @Max(value = 14400, message = "durationSeconds must be at most 14400")
        int durationSeconds,

        @NotBlank(message = "language is required")
        @Pattern(regexp = "^[a-z]{2}(-[A-Z]{2})?$", message = "language must look like en-US")
        String language,

        @NotBlank(message = "audioCodec is required")
        @Pattern(regexp = "^(PCMU|PCMA|OPUS|G722)$", message = "audioCodec must be PCMU, PCMA, OPUS or G722")
        String audioCodec,

        @Min(value = 8000, message = "sampleRateHz must be 8000, 16000 or 48000")
        @Max(value = 48000, message = "sampleRateHz must be 8000, 16000 or 48000")
        int sampleRateHz,

        @NotBlank(message = "referenceTranscript is required")
        String referenceTranscript) {
}
