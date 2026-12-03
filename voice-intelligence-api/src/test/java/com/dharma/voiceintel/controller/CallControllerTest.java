package com.dharma.voiceintel.controller;

import static org.hamcrest.Matchers.containsString;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

/** End-to-end HTTP tests: ingest, validation, idempotency, async analysis, intelligence. */
@SpringBootTest
@AutoConfigureMockMvc
class CallControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    private static final String CALL_JSON = """
            {"from": "+17165550100", "to": "+17165550101", "durationSeconds": 120,
             "language": "en-US", "audioCodec": "OPUS", "sampleRateHz": 48000,
             "referenceTranscript": "thank you this was excellent great help wonderful service today"}""";

    private String createCall() throws Exception {
        MvcResult result = mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(CALL_JSON))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("RECEIVED"))
                .andReturn();
        return objectMapper.readTree(result.getResponse().getContentAsString()).get("id").asText();
    }

    private String waitForReady(String id) throws Exception {
        for (int i = 0; i < 50; i++) {
            MvcResult result = mockMvc.perform(get("/v1/calls/" + id))
                    .andExpect(status().isOk())
                    .andReturn();
            JsonNode body = objectMapper.readTree(result.getResponse().getContentAsString());
            if ("READY".equals(body.get("status").asText())) {
                return body.get("status").asText();
            }
            Thread.sleep(100);
        }
        throw new AssertionError("call " + id + " never reached READY");
    }

    @Test
    void createAndFetchCall() throws Exception {
        String id = createCall();
        mockMvc.perform(get("/v1/calls/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(id))
                .andExpect(jsonPath("$.audioCodec").value("OPUS"));
    }

    @Test
    void createRejectsBadCodec() throws Exception {
        mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(CALL_JSON.replace("\"OPUS\"", "\"MP3\"")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.details[0]").value(containsString("audioCodec")));
    }

    @Test
    void createRejectsBadSampleRate() throws Exception {
        mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(CALL_JSON.replace("48000", "12000")))
                .andExpect(status().isBadRequest());
    }

    @Test
    void createRejectsBadPhoneNumber() throws Exception {
        mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(CALL_JSON.replace("+17165550100", "7165550100")))
                .andExpect(status().isBadRequest());
    }

    @Test
    void idempotentReplayReturns200WithHeader() throws Exception {
        mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .header("X-Idempotency-Key", "replay-key-1")
                        .content(CALL_JSON))
                .andExpect(status().isCreated());
        mockMvc.perform(post("/v1/calls")
                        .contentType(MediaType.APPLICATION_JSON)
                        .header("X-Idempotency-Key", "replay-key-1")
                        .content(CALL_JSON))
                .andExpect(status().isOk())
                .andExpect(header().string("X-Idempotent-Replay", "true"));
    }

    @Test
    void getUnknownCallReturns404() throws Exception {
        mockMvc.perform(get("/v1/calls/CA-does-not-exist"))
                .andExpect(status().isNotFound());
    }

    @Test
    void analyzeQueuesThenIntelligenceIsAvailable() throws Exception {
        String id = createCall();
        mockMvc.perform(post("/v1/calls/" + id + "/analyze"))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.id").value(id));
        assertTrue("READY".equals(waitForReady(id)));
        mockMvc.perform(get("/v1/calls/" + id + "/intelligence"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sentimentLabel").value("POSITIVE"))
                .andExpect(jsonPath("$.topics[0]").value("COMPLIMENT"))
                .andExpect(jsonPath("$.wordErrorRate").isNumber())
                .andExpect(jsonPath("$.latencyToFirstByteMs").isNumber());
    }

    @Test
    void intelligenceBeforeReadyReturns409() throws Exception {
        String id = createCall();
        mockMvc.perform(get("/v1/calls/" + id + "/intelligence"))
                .andExpect(status().isConflict());
    }

    @Test
    void analyzeUnknownCallReturns404() throws Exception {
        mockMvc.perform(post("/v1/calls/CA-does-not-exist/analyze"))
                .andExpect(status().isNotFound());
    }

    @Test
    void listCallsAndHealthAndMetrics() throws Exception {
        createCall();
        mockMvc.perform(get("/v1/calls?page=0&size=20"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.total").isNumber())
                .andExpect(jsonPath("$.calls").isArray());
        mockMvc.perform(get("/v1/calls?status=RECEIVED"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.calls").isArray());
        mockMvc.perform(get("/v1/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"));
        mockMvc.perform(get("/v1/metrics"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.callsCreated").isNumber());
    }
}
