package com.dharma.healthdevice.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record CreateDeviceRequest(
        @NotBlank @Size(max = 64) String deviceId,
        @NotBlank @Size(max = 128) String name,
        @NotBlank @Size(max = 128) String model,
        @NotBlank @Size(max = 128) String location) {
}
