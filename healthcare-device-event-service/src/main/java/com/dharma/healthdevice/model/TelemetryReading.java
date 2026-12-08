package com.dharma.healthdevice.model;

import java.time.Instant;

/** One telemetry reading from a connected healthcare device. */
public record TelemetryReading(
        String deviceId,
        String metric,
        double value,
        String unit,
        Instant timestamp,
        String idempotencyKey) {
}
