package com.dharma.healthdevice.service;

import com.dharma.healthdevice.model.Device;
import org.springframework.stereotype.Service;

import java.util.Collection;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/** Thread-safe in-memory device registry (a database table in production). */
@Service
public class DeviceRegistry {

    private final Map<String, Device> devices = new ConcurrentHashMap<>();

    /** Registers a device; empty if the id is already registered. */
    public Optional<Device> register(Device device) {
        Device existing = devices.putIfAbsent(device.deviceId(), device);
        return existing == null ? Optional.of(device) : Optional.empty();
    }

    public Optional<Device> find(String deviceId) {
        return Optional.ofNullable(devices.get(deviceId));
    }

    public Collection<Device> all() {
        return devices.values();
    }

    public int size() {
        return devices.size();
    }
}
