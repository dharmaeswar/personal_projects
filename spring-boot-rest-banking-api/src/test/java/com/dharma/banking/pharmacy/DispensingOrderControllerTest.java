package com.dharma.banking.pharmacy;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.is;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

@SpringBootTest
@AutoConfigureMockMvc
class DispensingOrderControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private String createOrder(String reference, String key) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/dispensing-orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"orderReference\":\"" + reference + "\",\"drugName\":\"Technetium-99m Sestamibi\","
                                + "\"doseActivityMbq\":740.00,\"quantity\":2,"
                                + "\"destinationSite\":\"Dublin Nuclear Pharmacy\","
                                + "\"idempotencyKey\":\"" + key + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("RECEIVED")))
                .andReturn();
        return result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void createThenAdvanceThroughLifecycle() throws Exception {
        String id = createOrder("CTRL-001", "ctrl-1");
        mockMvc.perform(post("/api/dispensing-orders/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"PREPARED\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("PREPARED")));
        mockMvc.perform(post("/api/dispensing-orders/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"QA_RELEASED\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("QA_RELEASED")));
        mockMvc.perform(post("/api/dispensing-orders/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"DISPATCHED\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("DISPATCHED")));
    }

    @Test
    void illegalTransitionReturns400() throws Exception {
        String id = createOrder("CTRL-002", "ctrl-2");
        mockMvc.perform(post("/api/dispensing-orders/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"DISPATCHED\"}"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/dispensing-orders/" + id))
                .andExpect(jsonPath("$.status", is("RECEIVED")));
    }

    @Test
    void unknownOrderReturns404() throws Exception {
        mockMvc.perform(get("/api/dispensing-orders/does-not-exist"))
                .andExpect(status().isNotFound());
    }

    @Test
    void validationErrorsReturn400() throws Exception {
        mockMvc.perform(post("/api/dispensing-orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"orderReference\":\"\",\"drugName\":\"\",\"doseActivityMbq\":0,"
                                + "\"quantity\":0,\"destinationSite\":\"\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.details", hasSize(5)));
    }

    @Test
    void eventsListGrowsWithTransitions() throws Exception {
        String id = createOrder("CTRL-005", "ctrl-5");
        mockMvc.perform(post("/api/dispensing-orders/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"PREPARED\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/dispensing-orders/" + id + "/events"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(2)))
                .andExpect(jsonPath("$[1].type", is("ORDER_PREPARED")));
    }

    @Test
    void idempotentReplayOverHttpCreatesOneOrder() throws Exception {
        String first = createOrder("CTRL-006", "ctrl-6");
        String second = createOrder("CTRL-006", "ctrl-6");
        assertEquals(first, second);
    }
}
