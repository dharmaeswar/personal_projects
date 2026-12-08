package com.dharma.healthdevice.controller;

import com.dharma.healthdevice.dto.CreateDeviceRequest;
import com.dharma.healthdevice.dto.ErrorResponse;
import com.dharma.healthdevice.model.Device;
import com.dharma.healthdevice.service.DeviceRegistry;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Collection;

@RestController
@RequestMapping("/api/v1/devices")
public class DeviceController {

    private final DeviceRegistry registry;

    public DeviceController(DeviceRegistry registry) {
        this.registry = registry;
    }

    @PostMapping
    public ResponseEntity<?> register(@Valid @RequestBody CreateDeviceRequest request) {
        Device device = new Device(request.deviceId(), request.name(), request.model(),
                request.location(), "ACTIVE");
        return registry.register(device)
                .<ResponseEntity<?>>map(d -> ResponseEntity.status(HttpStatus.CREATED).body(d))
                .orElseGet(() -> ResponseEntity.status(HttpStatus.CONFLICT)
                        .body(new ErrorResponse("duplicate_device",
                                "device already registered: " + request.deviceId())));
    }

    @GetMapping
    public Collection<Device> list() {
        return registry.all();
    }

    @GetMapping("/{deviceId}")
    public ResponseEntity<?> get(@PathVariable String deviceId) {
        return registry.find(deviceId)
                .<ResponseEntity<?>>map(ResponseEntity::ok)
                .orElseGet(() -> ResponseEntity.status(HttpStatus.NOT_FOUND)
                        .body(new ErrorResponse("device_not_found", "no such device: " + deviceId)));
    }
}
