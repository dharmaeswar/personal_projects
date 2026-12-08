package com.dharma.storeops;

import static org.hamcrest.Matchers.hasItem;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

@SpringBootTest
@AutoConfigureMockMvc
class OrderControllerTest {

    @Autowired
    private MockMvc mockMvc;

    private String newOrderJson() {
        return """
                {"storeId":"3505","customerName":"Demo Customer",
                 "lines":[{"sku":"PNT-INT-1G","quantity":2}],
                 "idempotencyKey":"key-mvc-%s"}""".formatted(UUID.randomUUID());
    }

    private String createOrder() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON).content(newOrderJson()))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("PLACED"))
                .andExpect(jsonPath("$.total").value(69.96))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void createFetchReadyAndPickupThroughTheApi() throws Exception {
        String id = createOrder();
        mockMvc.perform(get("/api/orders/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.customerName").value("Demo Customer"));
        mockMvc.perform(post("/api/orders/" + id + "/ready"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("READY_FOR_PICKUP"));
        mockMvc.perform(post("/api/orders/" + id + "/pickup"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("PICKED_UP"));
    }

    @Test
    void skippingReadyIsAConflict() throws Exception {
        String id = createOrder();
        mockMvc.perform(post("/api/orders/" + id + "/pickup"))
                .andExpect(status().isConflict());
    }

    @Test
    void unknownOrderIs404() throws Exception {
        mockMvc.perform(get("/api/orders/ORD-DOESNOTEXIST"))
                .andExpect(status().isNotFound());
    }

    @Test
    void invalidOrderBodyIs400() throws Exception {
        mockMvc.perform(post("/api/orders")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"storeId\":\"3505\",\"customerName\":\"X\",\"lines\":[],"
                                + "\"idempotencyKey\":\"key-mvc-bad\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void productCatalogListsSeededProducts() throws Exception {
        mockMvc.perform(get("/api/products"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(6));
        mockMvc.perform(get("/api/products?department=Paint"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].sku").value("PNT-INT-1G"));
    }

    @Test
    void healthAndMetricsRespond() throws Exception {
        mockMvc.perform(get("/api/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("UP"));
        mockMvc.perform(get("/api/metrics"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.products").value(6));
    }

    @Test
    void eventsLogRecordsOrderPlacement() throws Exception {
        String id = createOrder();
        mockMvc.perform(get("/api/events?type=ORDER_PLACED"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].entityId", hasItem(id)));
    }
}
