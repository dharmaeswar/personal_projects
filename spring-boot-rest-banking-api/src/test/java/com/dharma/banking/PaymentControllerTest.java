package com.dharma.banking;

import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.hamcrest.Matchers.is;
import static org.junit.jupiter.api.Assertions.assertEquals;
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
class PaymentControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private String createAccount(String balance) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/accounts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"ownerName\":\"Ada Lovelace\",\"accountType\":\"CHECKING\","
                                + "\"openingBalance\":" + balance + "}"))
                .andExpect(status().isCreated())
                .andReturn();
        return result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
    }

    private String authorize(String accountId, String amount, String key) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":" + amount
                                + ",\"currency\":\"USD\",\"merchant\":\"Corner Grocery\","
                                + "\"idempotencyKey\":\"" + key + "\"}"))
                .andExpect(status().isOk())
                .andReturn();
        return result.getResponse().getContentAsString();
    }

    @Test
    void authorizeApproveThenCaptureSettles() throws Exception {
        String accountId = createAccount("100.00");
        String body = authorize(accountId, "30.00", "ctrl-1");
        String paymentId = body.split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/payments/" + paymentId + "/capture"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("CAPTURED")));
        mockMvc.perform(get("/api/accounts/" + accountId))
                .andExpect(jsonPath("$.balance", is(70.0)));
    }

    @Test
    void authorizeBeyondBalanceReturnsDeclinedStatus() throws Exception {
        String accountId = createAccount("50.00");
        mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":60.00,"
                                + "\"currency\":\"USD\",\"merchant\":\"Corner Grocery\","
                                + "\"idempotencyKey\":\"ctrl-2\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("DECLINED")));
    }

    @Test
    void authorizeWithBadCurrencyIsRejected() throws Exception {
        String accountId = createAccount("100.00");
        mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":10.00,"
                                + "\"currency\":\"US\",\"merchant\":\"Corner Grocery\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void eventsEndpointListsOutboxEntries() throws Exception {
        String accountId = createAccount("100.00");
        authorize(accountId, "10.00", "ctrl-3");
        // The outbox is shared across tests in this context, so assert presence,
        // not an exact size.
        mockMvc.perform(get("/api/payments/events"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].type", hasItem("PAYMENT_AUTHORIZED")));
    }

    @Test
    void authorizeWithMastercardRoutesAndMasksTheCard() throws Exception {
        String accountId = createAccount("100.00");
        mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":10.00,"
                                + "\"currency\":\"USD\",\"merchant\":\"Corner Grocery\","
                                + "\"cardNumber\":\"5111111111111111\","
                                + "\"idempotencyKey\":\"ctrl-4\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("AUTHORIZED")))
                .andExpect(jsonPath("$.network", is("MASTERCARD")))
                .andExpect(jsonPath("$.maskedPan", is("**** **** **** 1111")));
    }

    @Test
    void authorizeWithUnknownNetworkIsDeclined() throws Exception {
        String accountId = createAccount("100.00");
        mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":10.00,"
                                + "\"currency\":\"USD\",\"merchant\":\"Corner Grocery\","
                                + "\"cardNumber\":\"6011111111111117\","
                                + "\"idempotencyKey\":\"ctrl-5\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("DECLINED")))
                .andExpect(jsonPath("$.reason", is("UNSUPPORTED_NETWORK")));
    }

    @Test
    void authorizeWithBadCardNumberIsRejected() throws Exception {
        String accountId = createAccount("100.00");
        mockMvc.perform(post("/api/payments/authorize")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"amount\":10.00,"
                                + "\"currency\":\"USD\",\"merchant\":\"Corner Grocery\","
                                + "\"cardNumber\":\"4111\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void switchMetricsEndpointCountsDecisions() throws Exception {
        // Metrics are shared across tests in this context, so assert the delta
        // from one LOCAL authorization, not an absolute count.
        int before = localAuthorizedCount();
        String accountId = createAccount("100.00");
        authorize(accountId, "10.00", "ctrl-6");
        assertEquals(before + 1, localAuthorizedCount());
    }

    private int localAuthorizedCount() throws Exception {
        MvcResult result = mockMvc.perform(get("/api/payments/switch/metrics"))
                .andExpect(status().isOk())
                .andReturn();
        com.fasterxml.jackson.databind.JsonNode root =
                new com.fasterxml.jackson.databind.ObjectMapper()
                        .readTree(result.getResponse().getContentAsString());
        com.fasterxml.jackson.databind.JsonNode local = root.path("LOCAL");
        return local.isMissingNode() ? 0 : local.path("AUTHORIZED").asInt(0);
    }
}
