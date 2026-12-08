package com.dharma.healthdevice;

import com.dharma.healthdevice.model.TelemetryReading;
import com.dharma.healthdevice.service.TelemetryPipeline;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;

class TelemetryPipelineTest {

    @Test
    void storesValidReadingAndCountsIt() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        TelemetryPipeline.IngestResult result =
                pipeline.ingest("DEV-1", "HEART_RATE", 72, "/min", "k1");
        assertEquals(TelemetryPipeline.Outcome.STORED, result.outcome());
        assertEquals(1, pipeline.readingsFor("DEV-1").size());
        assertEquals(72.0, pipeline.readingsFor("DEV-1").get(0).value());
        assertEquals(1L, pipeline.metrics().get("processed"));
    }

    @Test
    void replayedIdempotencyKeyIsADuplicateNotASecondReading() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        pipeline.ingest("DEV-1", "HEART_RATE", 72, "/min", "k1");
        TelemetryPipeline.IngestResult replay =
                pipeline.ingest("DEV-1", "HEART_RATE", 72, "/min", "k1");
        assertEquals(TelemetryPipeline.Outcome.DUPLICATE, replay.outcome());
        assertEquals(1, pipeline.readingsFor("DEV-1").size());
        assertEquals(1L, pipeline.metrics().get("duplicates"));
    }

    @Test
    void sameKeyOnAnotherDeviceIsNotADuplicate() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        pipeline.ingest("DEV-1", "HEART_RATE", 72, "/min", "k1");
        TelemetryPipeline.IngestResult other =
                pipeline.ingest("DEV-2", "HEART_RATE", 80, "/min", "k1");
        assertEquals(TelemetryPipeline.Outcome.STORED, other.outcome());
    }

    @Test
    void unknownMetricIsRejected() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        TelemetryPipeline.IngestResult result =
                pipeline.ingest("DEV-1", "BLOOD_SUGAR", 90, "mg/dL", null);
        assertEquals(TelemetryPipeline.Outcome.REJECTED, result.outcome());
        assertEquals(0, pipeline.readingsFor("DEV-1").size());
        assertEquals(1L, pipeline.metrics().get("rejected"));
    }

    @Test
    void outOfRangeValueIsRejected() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        TelemetryPipeline.IngestResult result =
                pipeline.ingest("DEV-1", "HEART_RATE", 900, "/min", null);
        assertEquals(TelemetryPipeline.Outcome.REJECTED, result.outcome());
        assertEquals(0, pipeline.readingsFor("DEV-1").size());
    }

    @Test
    void batchIngestReportsPerItemOutcomes() {
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        List<TelemetryReading> batch = List.of(
                new TelemetryReading("DEV-1", "HEART_RATE", 72, "/min", Instant.now(), "b1"),
                new TelemetryReading("DEV-1", "BLOOD_SUGAR", 90, "mg/dL", Instant.now(), "b2"),
                new TelemetryReading("DEV-1", "TEMPERATURE", 37.0, "Cel", Instant.now(), "b3"));
        List<TelemetryPipeline.IngestResult> results = pipeline.ingestBatch("DEV-1", batch);
        assertEquals(TelemetryPipeline.Outcome.STORED, results.get(0).outcome());
        assertEquals(TelemetryPipeline.Outcome.REJECTED, results.get(1).outcome());
        assertEquals(TelemetryPipeline.Outcome.STORED, results.get(2).outcome());
        assertEquals(2, pipeline.readingsFor("DEV-1").size());
    }
}
