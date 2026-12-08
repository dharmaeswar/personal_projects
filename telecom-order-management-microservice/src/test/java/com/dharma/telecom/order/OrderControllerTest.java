package com.dharma.telecom.order;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class OrderControllerTest {

    @Autowired
    private MockMvc mockMvc;

    private static final String ORDER_BODY = """
            {"customerId":"CUST-9","lines":[{"planCode":"BIZ-UNLTD","quantity":2,"unitPrice":45.00}]}""";

    @Test
    void createThenProcessThenGet() throws Exception {
        String created = mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .header("X-Idempotency-Key", "ctrl-key-1")
                        .content(ORDER_BODY))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("CREATED"))
                .andExpect(jsonPath("$.totalAmount").value(90.00))
                .andReturn().getResponse().getContentAsString();
        String id = created.split("\"id\":\"")[1].split("\"")[0];

        mockMvc.perform(post("/api/orders/" + id + "/process"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("FULFILLED"));

        mockMvc.perform(get("/api/orders/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.customerId").value("CUST-9"));
    }

    @Test
    void idempotentReplayOverHttp() throws Exception {
        String first = mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .header("X-Idempotency-Key", "ctrl-key-2")
                        .content(ORDER_BODY))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String replay = mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .header("X-Idempotency-Key", "ctrl-key-2")
                        .content(ORDER_BODY))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String firstId = first.split("\"id\":\"")[1].split("\"")[0];
        String replayId = replay.split("\"id\":\"")[1].split("\"")[0];
        org.junit.jupiter.api.Assertions.assertEquals(firstId, replayId);
    }

    @Test
    void unknownOrderReturns404() throws Exception {
        mockMvc.perform(get("/api/orders/no-such-id"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").value("Not Found"));
    }

    @Test
    void invalidBodyReturns400() throws Exception {
        mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"customerId\":\"\",\"lines\":[]}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("Validation Failed"));
    }

    @Test
    void cancelFulfilledOrderReturns409() throws Exception {
        String created = mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(ORDER_BODY))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String id = created.split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/orders/" + id + "/process"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/orders/" + id + "/cancel"))
                .andExpect(status().isConflict());
    }

    @Test
    void invalidPageSizeReturns400() throws Exception {
        mockMvc.perform(get("/api/orders?page=0&size=500"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void opsHealthAndTriageEndpoints() throws Exception {
        mockMvc.perform(get("/ops/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"));
        mockMvc.perform(get("/api/triage"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(0)));
        mockMvc.perform(get("/ops/cache"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.hits").exists());
    }
}
