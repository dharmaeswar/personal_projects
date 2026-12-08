package com.dharma.healthdevice.controller;

import com.dharma.healthdevice.dto.ErrorResponse;
import com.dharma.healthdevice.dto.TelemetryRequest;
import com.dharma.healthdevice.model.TelemetryReading;
import com.dharma.healthdevice.service.DeviceRegistry;
import com.dharma.healthdevice.service.FhirMapper;
import com.dharma.healthdevice.service.Hl7Parser;
import com.dharma.healthdevice.service.TelemetryPipeline;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/v1")
public class TelemetryController {

    private final DeviceRegistry registry;
    private final TelemetryPipeline pipeline;
    private final Hl7Parser hl7Parser = new Hl7Parser();
    private final FhirMapper fhirMapper = new FhirMapper();

    public TelemetryController(DeviceRegistry registry, TelemetryPipeline pipeline) {
        this.registry = registry;
        this.pipeline = pipeline;
    }

    @PostMapping("/devices/{deviceId}/telemetry")
    public ResponseEntity<?> ingest(@PathVariable String deviceId,
                                    @Valid @RequestBody TelemetryRequest request) {
        if (registry.find(deviceId).isEmpty()) {
            return notFound(deviceId);
        }
        TelemetryPipeline.IngestResult result = pipeline.ingest(deviceId, request.metric(),
                request.value(), request.unit(), request.idempotencyKey());
        return switch (result.outcome()) {
            case STORED -> ResponseEntity.status(HttpStatus.CREATED)
                    .body(Map.of("status", "stored", "deviceId", deviceId,
                            "metric", request.metric()));
            case DUPLICATE -> ResponseEntity.ok(Map.of("status", "duplicate",
                    "detail", result.detail()));
            case REJECTED -> ResponseEntity.status(HttpStatus.UNPROCESSABLE_ENTITY)
                    .body(new ErrorResponse("invalid_reading", result.detail()));
        };
    }

    /** Batch ingest: up to 100 readings in one call; results are per item. */
    @PostMapping("/devices/{deviceId}/telemetry/batch")
    public ResponseEntity<?> ingestBatch(@PathVariable String deviceId,
                                         @Valid @RequestBody List<@Valid TelemetryRequest> requests) {
        if (registry.find(deviceId).isEmpty()) {
            return notFound(deviceId);
        }
        if (requests.size() > 100) {
            return ResponseEntity.status(HttpStatus.PAYLOAD_TOO_LARGE)
                    .body(new ErrorResponse("batch_too_large", "max 100 readings per batch"));
        }
        List<TelemetryReading> readings = requests.stream()
                .map(r -> new TelemetryReading(deviceId, r.metric(), r.value(), r.unit(),
                        Instant.now(), r.idempotencyKey()))
                .toList();
        List<TelemetryPipeline.IngestResult> results = pipeline.ingestBatch(deviceId, readings);
        long stored = results.stream()
                .filter(r -> r.outcome() == TelemetryPipeline.Outcome.STORED).count();
        long duplicates = results.stream()
                .filter(r -> r.outcome() == TelemetryPipeline.Outcome.DUPLICATE).count();
        long rejected = results.stream()
                .filter(r -> r.outcome() == TelemetryPipeline.Outcome.REJECTED).count();
        return ResponseEntity.ok(Map.of("stored", stored, "duplicates", duplicates,
                "rejected", rejected));
    }

    /** Accept a raw HL7 v2 ORU^R01 message and ingest every OBX observation. */
    @PostMapping(value = "/devices/{deviceId}/hl7", consumes = MediaType.TEXT_PLAIN_VALUE)
    public ResponseEntity<?> ingestHl7(@PathVariable String deviceId,
                                       @RequestBody String hl7) {
        if (registry.find(deviceId).isEmpty()) {
            return notFound(deviceId);
        }
        Hl7Parser.ParseResult parsed;
        try {
            parsed = hl7Parser.parse(deviceId, hl7);
        } catch (IllegalArgumentException e) {
            return ResponseEntity.status(HttpStatus.UNPROCESSABLE_ENTITY)
                    .body(new ErrorResponse("invalid_hl7", e.getMessage()));
        }
        List<TelemetryPipeline.IngestResult> results =
                pipeline.ingestBatch(deviceId, parsed.readings());
        long stored = results.stream()
                .filter(r -> r.outcome() == TelemetryPipeline.Outcome.STORED).count();
        return ResponseEntity.ok(Map.of("stored", stored,
                "skippedUnknownCodes", parsed.skippedUnknownCodes(),
                "patientId", parsed.patientId() == null ? "" : parsed.patientId()));
    }

    @GetMapping("/devices/{deviceId}/readings")
    public ResponseEntity<?> readings(@PathVariable String deviceId) {
        if (registry.find(deviceId).isEmpty()) {
            return notFound(deviceId);
        }
        return ResponseEntity.ok(pipeline.readingsFor(deviceId));
    }

    /** The same readings as FHIR R4 Observation resources, for EHR consumers. */
    @GetMapping("/devices/{deviceId}/readings/fhir")
    public ResponseEntity<?> readingsFhir(@PathVariable String deviceId) {
        if (registry.find(deviceId).isEmpty()) {
            return notFound(deviceId);
        }
        List<Map<String, Object>> observations = pipeline.readingsFor(deviceId).stream()
                .map(fhirMapper::toObservation)
                .toList();
        return ResponseEntity.ok(Map.of("resourceType", "Bundle", "type", "collection",
                "entry", observations));
    }

    @GetMapping("/pipeline/metrics")
    public Map<String, Long> metrics() {
        return pipeline.metrics();
    }

    @GetMapping("/pipeline/dead-letters")
    public List<?> deadLetters() {
        return pipeline.deadLetters();
    }

    private ResponseEntity<ErrorResponse> notFound(String deviceId) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse("device_not_found", "no such device: " + deviceId));
    }
}
