package com.dharma.healthdevice;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class TelemetryApiTest {

    @Autowired
    private MockMvc mockMvc;

    private String newDeviceId() {
        return "DEV-" + UUID.randomUUID().toString().substring(0, 8);
    }

    private void register(String deviceId) throws Exception {
        mockMvc.perform(post("/api/v1/devices")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"deviceId":"%s","name":"Monitor","model":"MX-100","location":"Irvine"}"""
                                .formatted(deviceId)))
                .andExpect(status().isCreated());
    }

    @Test
    void registerThenGetDevice() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(get("/api/v1/devices/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.deviceId").value(id));
    }

    @Test
    void duplicateRegistrationIsConflict() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(post("/api/v1/devices")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"deviceId":"%s","name":"Monitor","model":"MX-100","location":"Irvine"}"""
                                .formatted(id)))
                .andExpect(status().isConflict());
    }

    @Test
    void telemetryForUnknownDeviceIs404() throws Exception {
        mockMvc.perform(post("/api/v1/devices/NOPE/telemetry")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"metric":"HEART_RATE","value":72,"unit":"/min"}"""))
                .andExpect(status().isNotFound());
    }

    @Test
    void ingestReadingThenReadItBack() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(post("/api/v1/devices/" + id + "/telemetry")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"metric":"HEART_RATE","value":72,"unit":"/min","idempotencyKey":"t1"}"""))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("stored"));
        // Same key again: duplicate, not a second reading.
        mockMvc.perform(post("/api/v1/devices/" + id + "/telemetry")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"metric":"HEART_RATE","value":72,"unit":"/min","idempotencyKey":"t1"}"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("duplicate"));
        mockMvc.perform(get("/api/v1/devices/" + id + "/readings"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1));
    }

    @Test
    void invalidReadingIs422() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(post("/api/v1/devices/" + id + "/telemetry")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"metric":"HEART_RATE","value":900,"unit":"/min"}"""))
                .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void batchIngestCountsOutcomes() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(post("/api/v1/devices/" + id + "/telemetry/batch")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                [{"metric":"HEART_RATE","value":72,"unit":"/min"},
                                 {"metric":"BLOOD_SUGAR","value":90,"unit":"mg/dL"}]"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.stored").value(1))
                .andExpect(jsonPath("$.rejected").value(1));
    }

    @Test
    void hl7IngestAndFhirReadback() throws Exception {
        String id = newDeviceId();
        register(id);
        String hl7 = "MSH|^~\\&|DEVICE|IRVINE|EHR|HOSP|20261208||ORU^R01|MSG1|P|2.5\r"
                + "PID|1||PAT123^^^HOSP^MR\r"
                + "OBX|1|NM|8867-4^Heart rate^LN||72|/min|||||F\r";
        mockMvc.perform(post("/api/v1/devices/" + id + "/hl7")
                        .contentType(MediaType.TEXT_PLAIN)
                        .content(hl7))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.stored").value(1))
                .andExpect(jsonPath("$.patientId").value("PAT123"));
        mockMvc.perform(get("/api/v1/devices/" + id + "/readings/fhir"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.resourceType").value("Bundle"))
                .andExpect(jsonPath("$.entry[0].resourceType").value("Observation"))
                .andExpect(jsonPath("$.entry[0].code.coding[0].code").value("8867-4"));
    }

    @Test
    void badHl7Is422() throws Exception {
        String id = newDeviceId();
        register(id);
        mockMvc.perform(post("/api/v1/devices/" + id + "/hl7")
                        .contentType(MediaType.TEXT_PLAIN)
                        .content("PID|1||PAT123\r"))
                .andExpect(status().isUnprocessableEntity());
    }

    @Test
    void blankDeviceIdIs400() throws Exception {
        mockMvc.perform(post("/api/v1/devices")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"deviceId":"","name":"Monitor","model":"MX-100","location":"Irvine"}"""))
                .andExpect(status().isBadRequest());
    }

    @Test
    void metricsEndpointResponds() throws Exception {
        mockMvc.perform(get("/api/v1/pipeline/metrics"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.processed").exists());
    }
}
