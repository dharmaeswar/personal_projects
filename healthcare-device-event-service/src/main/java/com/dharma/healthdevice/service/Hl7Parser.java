package com.dharma.healthdevice.service;

import com.dharma.healthdevice.model.TelemetryReading;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * Minimal HL7 v2 parser for ORU^R01 unsolicited observation messages.
 * Understands MSH (message header), PID (patient) and OBX (observation)
 * segments; anything else is ignored. OBX-3 carries a LOINC code, OBX-5
 * the value, OBX-6 the unit. Unknown LOINC codes are skipped and counted,
 * never silently treated as a known metric.
 *
 * <p>Example accepted message (segments separated by CR or LF):
 * <pre>
 * MSH|^~\&amp;|DEVICE|IRVINE|EHR|HOSP|20261208||ORU^R01|MSG1|P|2.5
 * PID|1||PAT123^^^HOSP^MR
 * OBX|1|NM|8867-4^Heart rate^LN||72|/min|||||F
 * </pre>
 */
public class Hl7Parser {

    /** LOINC code -> metric name, unit. */
    public static final Map<String, String[]> KNOWN_CODES = Map.of(
            "8867-4", new String[]{"HEART_RATE", "/min"},
            "8310-5", new String[]{"TEMPERATURE", "Cel"},
            "8480-6", new String[]{"SYSTOLIC_BP", "mm[Hg]"},
            "8462-4", new String[]{"DIASTOLIC_BP", "mm[Hg]"},
            "2708-6", new String[]{"OXYGEN_SATURATION", "%"});

    public record ParseResult(List<TelemetryReading> readings, int skippedUnknownCodes,
                              String patientId) {
    }

    public ParseResult parse(String deviceId, String hl7) {
        if (hl7 == null || hl7.isBlank()) {
            throw new IllegalArgumentException("empty HL7 message");
        }
        String[] segments = hl7.split("[\\r\\n]+");
        boolean sawMsh = false;
        String patientId = null;
        List<TelemetryReading> readings = new ArrayList<>();
        int skipped = 0;

        for (String segment : segments) {
            if (segment.isBlank()) {
                continue;
            }
            String[] fields = segment.split("\\|", -1);
            switch (fields[0]) {
                case "MSH" -> {
                    sawMsh = true;
                    if (fields.length < 9 || !"ORU^R01".equals(fields[8])) {
                        throw new IllegalArgumentException(
                                "unsupported message type: " + (fields.length > 8 ? fields[8] : "?"));
                    }
                }
                case "PID" -> {
                    if (fields.length > 3 && !fields[3].isBlank()) {
                        patientId = fields[3].split("\\^")[0];
                    }
                }
                case "OBX" -> {
                    if (fields.length < 6 || fields[5].isBlank()) {
                        throw new IllegalArgumentException("OBX segment missing value (OBX-5)");
                    }
                    String code = fields[3].split("\\^")[0];
                    String[] known = KNOWN_CODES.get(code);
                    if (known == null) {
                        skipped++;
                        continue;
                    }
                    double value;
                    try {
                        value = Double.parseDouble(fields[5]);
                    } catch (NumberFormatException e) {
                        throw new IllegalArgumentException(
                                "OBX-5 not numeric for code " + code + ": " + fields[5]);
                    }
                    String unit = fields.length > 6 && !fields[6].isBlank() ? fields[6] : known[1];
                    readings.add(new TelemetryReading(deviceId, known[0], value, unit,
                            Instant.now(), null));
                }
                default -> {
                    // Other segments (PV1, OBR, ...) carry no readings; ignore.
                }
            }
        }
        if (!sawMsh) {
            throw new IllegalArgumentException("missing MSH segment");
        }
        if (readings.isEmpty() && skipped == 0) {
            throw new IllegalArgumentException("message contains no OBX observation");
        }
        return new ParseResult(List.copyOf(readings), skipped, patientId);
    }
}
