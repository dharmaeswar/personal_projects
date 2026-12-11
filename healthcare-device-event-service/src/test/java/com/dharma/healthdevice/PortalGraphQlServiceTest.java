package com.dharma.healthdevice;

import com.dharma.healthdevice.model.Device;
import com.dharma.healthdevice.service.DeviceRegistry;
import com.dharma.healthdevice.service.PortalGraphQlService;
import com.dharma.healthdevice.service.TelemetryPipeline;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class PortalGraphQlServiceTest {

    private PortalGraphQlService graphQl;

    @BeforeEach
    void setUp() {
        DeviceRegistry registry = new DeviceRegistry();
        TelemetryPipeline pipeline = new TelemetryPipeline(3);
        registry.register(new Device("PUMP-01", "Infusion pump", "IP-200", "Madison", "ACTIVE"));
        registry.register(new Device("MON-02", "Vitals monitor", "VM-9", "Madison", "ACTIVE"));
        pipeline.ingest("PUMP-01", "HEART_RATE", 72, "/min", "k1");
        pipeline.ingest("PUMP-01", "HEART_RATE", 75, "/min", "k2");
        pipeline.ingest("PUMP-01", "TEMPERATURE", 36.8, "Cel", "k3");
        graphQl = new PortalGraphQlService(registry, pipeline);
    }

    @Test
    void selectsOnlyRequestedFields() {
        var result = graphQl.execute("{ device(id: \"PUMP-01\") { name readingCount } }");
        assertTrue(result.ok(), result.errors().toString());
        @SuppressWarnings("unchecked")
        Map<String, Object> device = (Map<String, Object>) result.data().get("device");
        assertEquals(Map.of("name", "Infusion pump", "readingCount", 3), device);
    }

    @Test
    void nestedMetricsSelectionSummarisesPerMetric() {
        var result = graphQl.execute(
                "{ device(id: \"PUMP-01\") { deviceId metrics { metric count latestValue } } }");
        assertTrue(result.ok(), result.errors().toString());
        @SuppressWarnings("unchecked")
        Map<String, Object> device = (Map<String, Object>) result.data().get("device");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> metrics = (List<Map<String, Object>>) device.get("metrics");
        assertEquals(2, metrics.size());
        assertEquals(Map.of("metric", "HEART_RATE", "count", 2, "latestValue", 75.0), metrics.get(0));
        assertEquals("TEMPERATURE", metrics.get(1).get("metric"));
    }

    @Test
    void devicesListIsSortedById() {
        var result = graphQl.execute("{ devices { deviceId } }");
        assertTrue(result.ok(), result.errors().toString());
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> devices = (List<Map<String, Object>>) result.data().get("devices");
        assertEquals(List.of("MON-02", "PUMP-01"),
                devices.stream().map(d -> d.get("deviceId")).toList());
    }

    @Test
    void unknownFieldIsRejectedNotIgnored() {
        var result = graphQl.execute("{ device(id: \"PUMP-01\") { name patientName } }");
        assertFalse(result.ok());
        assertTrue(result.errors().get(0).contains("patientName"));
    }

    @Test
    void unknownDeviceReturnsNullDataWithError() {
        var result = graphQl.execute("{ device(id: \"NOPE-99\") { name } }");
        assertFalse(result.ok());
        assertNull(result.data().get("device"));
        assertTrue(result.errors().get(0).contains("NOPE-99"));
    }

    @Test
    void malformedQueriesAreRejected() {
        assertFalse(graphQl.execute("").ok());
        assertFalse(graphQl.execute("device(id: \"PUMP-01\") { name }").ok());
        assertFalse(graphQl.execute("{ patients { name } }").ok());
        assertFalse(graphQl.execute("{ device(id: \"PUMP-01\") { } }").ok());
    }
}
