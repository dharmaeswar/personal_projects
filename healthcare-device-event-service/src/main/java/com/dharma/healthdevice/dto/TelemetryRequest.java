package com.dharma.healthdevice.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record TelemetryRequest(
        @NotBlank String metric,
        double value,
        @NotBlank String unit,
        @Size(max = 128) String idempotencyKey) {
}
