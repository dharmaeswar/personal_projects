package com.dharma.healthdevice.service;

import com.dharma.healthdevice.model.TelemetryReading;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Maps a telemetry reading to a FHIR R4 Observation resource shape, the
 * format an EHR expects over a FHIR API. The map serializes to JSON with
 * Jackson; the resource is deliberately minimal (no narrative, no extensions).
 */
public class FhirMapper {

    /** Metric name -> LOINC code and display. */
    private static final Map<String, String[]> METRICS = Map.of(
            "HEART_RATE", new String[]{"8867-4", "Heart rate"},
            "TEMPERATURE", new String[]{"8310-5", "Body temperature"},
            "SYSTOLIC_BP", new String[]{"8480-6", "Systolic blood pressure"},
            "DIASTOLIC_BP", new String[]{"8462-4", "Diastolic blood pressure"},
            "OXYGEN_SATURATION", new String[]{"2708-6", "Oxygen saturation in Arterial blood"});

    public Map<String, Object> toObservation(TelemetryReading reading) {
        String[] loinc = METRICS.get(reading.metric());
        if (loinc == null) {
            throw new IllegalArgumentException("no LOINC mapping for metric " + reading.metric());
        }
        Map<String, Object> obs = new LinkedHashMap<>();
        obs.put("resourceType", "Observation");
        obs.put("status", "final");
        obs.put("code", Map.of("coding", List.of(Map.of(
                "system", "http://loinc.org",
                "code", loinc[0],
                "display", loinc[1]))));
        obs.put("subject", Map.of("reference", "Device/" + reading.deviceId()));
        obs.put("effectiveDateTime", reading.timestamp().toString());
        obs.put("valueQuantity", Map.of(
                "value", reading.value(),
                "unit", reading.unit(),
                "system", "http://unitsofmeasure.org",
                "code", reading.unit()));
        return obs;
    }
}
