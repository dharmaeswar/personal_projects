package com.dharma.voiceintel.dto;

import com.dharma.voiceintel.model.Intelligence;
import java.util.List;

/** Public shape of the intelligence extracted from one call. */
public record IntelligenceResponse(
        String callId,
        String transcript,
        double sentimentScore,
        String sentimentLabel,
        String summary,
        List<String> topics,
        double wordErrorRate,
        long latencyToFirstByteMs,
        double voiceNaturalness,
        int referenceWords,
        int errorWords) {

    public static IntelligenceResponse from(String callId, Intelligence intel) {
        return new IntelligenceResponse(callId, intel.transcript(), intel.sentimentScore(),
                intel.sentimentLabel(), intel.summary(), intel.topics(),
                intel.quality().wordErrorRate(), intel.quality().latencyToFirstByteMs(),
                intel.quality().voiceNaturalness(), intel.quality().referenceWords(),
                intel.quality().errorWords());
    }
}
