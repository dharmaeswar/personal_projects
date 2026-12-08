package com.dharma.healthdevice;

import com.dharma.healthdevice.service.Hl7Parser;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class Hl7ParserTest {

    private static final String ORU =
            "MSH|^~\\&|DEVICE|IRVINE|EHR|HOSP|20261208||ORU^R01|MSG1|P|2.5\r"
            + "PID|1||PAT123^^^HOSP^MR\r"
            + "OBX|1|NM|8867-4^Heart rate^LN||72|/min|||||F\r"
            + "OBX|2|NM|2708-6^Oxygen saturation^LN||98|%|||||F\r";

    private final Hl7Parser parser = new Hl7Parser();

    @Test
    void parsesObservationsAndPatientId() {
        Hl7Parser.ParseResult result = parser.parse("DEV-1", ORU);
        assertEquals(2, result.readings().size());
        assertEquals("HEART_RATE", result.readings().get(0).metric());
        assertEquals(72.0, result.readings().get(0).value());
        assertEquals("OXYGEN_SATURATION", result.readings().get(1).metric());
        assertEquals("PAT123", result.patientId());
        assertEquals(0, result.skippedUnknownCodes());
    }

    @Test
    void skipsUnknownLoincCodeInsteadOfFailing() {
        String hl7 = ORU + "OBX|3|NM|9999-9^Unknown^LN||5|u|||||F\r";
        Hl7Parser.ParseResult result = parser.parse("DEV-1", hl7);
        assertEquals(2, result.readings().size());
        assertEquals(1, result.skippedUnknownCodes());
    }

    @Test
    void rejectsMessageWithoutMsh() {
        String hl7 = "PID|1||PAT123^^^HOSP^MR\rOBX|1|NM|8867-4^Heart rate^LN||72|/min|||||F\r";
        assertThrows(IllegalArgumentException.class, () -> parser.parse("DEV-1", hl7));
    }

    @Test
    void rejectsUnsupportedMessageType() {
        String hl7 = "MSH|^~\\&|DEVICE|IRVINE|EHR|HOSP|20261208||ADT^A01|MSG1|P|2.5\r";
        assertThrows(IllegalArgumentException.class, () -> parser.parse("DEV-1", hl7));
    }

    @Test
    void rejectsNonNumericObxValue() {
        String hl7 = "MSH|^~\\&|DEVICE|IRVINE|EHR|HOSP|20261208||ORU^R01|MSG1|P|2.5\r"
                + "OBX|1|NM|8867-4^Heart rate^LN||high|/min|||||F\r";
        IllegalArgumentException e =
                assertThrows(IllegalArgumentException.class, () -> parser.parse("DEV-1", hl7));
        assertTrue(e.getMessage().contains("not numeric"));
    }

    @Test
    void rejectsEmptyMessage() {
        assertThrows(IllegalArgumentException.class, () -> parser.parse("DEV-1", ""));
    }

    @Test
    void rejectsMessageWithNoObservations() {
        String hl7 = "MSH|^~\\&|DEVICE|IRVINE|EHR|HOSP|20261208||ORU^R01|MSG1|P|2.5\r";
        assertThrows(IllegalArgumentException.class, () -> parser.parse("DEV-1", hl7));
    }
}
