package com.dharma.healthdevice.model;

/** A registered healthcare device (infusion pump, monitor, imaging device). */
public record Device(
        String deviceId,
        String name,
        String model,
        String location,
        String status) {
}
