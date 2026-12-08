package com.dharma.healthdevice;

import com.dharma.healthdevice.model.TelemetryReading;
import com.dharma.healthdevice.service.FhirMapper;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class FhirMapperTest {

    private final FhirMapper mapper = new FhirMapper();

    @Test
    void mapsHeartRateToObservation() {
        TelemetryReading reading = new TelemetryReading("DEV-1", "HEART_RATE", 72, "/min",
                Instant.parse("2026-12-08T17:00:00Z"), null);
        Map<String, Object> obs = mapper.toObservation(reading);
        assertEquals("Observation", obs.get("resourceType"));
        assertEquals("final", obs.get("status"));
        assertEquals(Map.of("reference", "Device/DEV-1"), obs.get("subject"));
        assertEquals("2026-12-08T17:00:00Z", obs.get("effectiveDateTime"));
        @SuppressWarnings("unchecked")
        Map<String, Object> code = (Map<String, Object>) obs.get("code");
        @SuppressWarnings("unchecked")
        List<Map<String, String>> coding = (List<Map<String, String>>) code.get("coding");
        assertEquals("8867-4", coding.get(0).get("code"));
        assertEquals("http://loinc.org", coding.get(0).get("system"));
        @SuppressWarnings("unchecked")
        Map<String, Object> value = (Map<String, Object>) obs.get("valueQuantity");
        assertEquals(72.0, value.get("value"));
        assertEquals("/min", value.get("unit"));
    }

    @Test
    void rejectsUnmappedMetric() {
        TelemetryReading reading = new TelemetryReading("DEV-1", "BLOOD_SUGAR", 90, "mg/dL",
                Instant.now(), null);
        assertThrows(IllegalArgumentException.class, () -> mapper.toObservation(reading));
    }
}
