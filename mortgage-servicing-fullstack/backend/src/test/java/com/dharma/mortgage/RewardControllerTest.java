package com.dharma.mortgage;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class RewardControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private static final String NEW_ACCOUNT = """
            {"agentId":"AGT-1001","displayName":"Demo Field Agent"}""";

    private String createAccount() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/rewards/accounts")
                        .contentType(MediaType.APPLICATION_JSON).content(NEW_ACCOUNT))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.pointsBalance").value(0))
                .andExpect(jsonPath("$.tier").value("BRONZE"))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void earnRedeemAndTierThroughTheApi() throws Exception {
        String id = createAccount();
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":1200,"activity":"COMPLETED_CLIENT_VISIT",
                                 "idempotencyKey":"earn-1"}"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.pointsBalance").value(1200))
                .andExpect(jsonPath("$.tier").value("SILVER"));
        // Replaying the same idempotency key credits nothing.
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":1200,"activity":"COMPLETED_CLIENT_VISIT",
                                 "idempotencyKey":"earn-1"}"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.pointsBalance").value(1200));
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/redeem")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":200,"reward":"GIFT_CARD_25"}"""))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.pointsBalance").value(1000))
                .andExpect(jsonPath("$.tier").value("SILVER"));
    }

    @Test
    void redeemAboveBalanceReturns422() throws Exception {
        String id = createAccount();
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":100,"activity":"COMPLETED_CLIENT_VISIT"}"""))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/redeem")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":101,"reward":"GIFT_CARD_25"}"""))
                .andExpect(status().isUnprocessableEntity())
                .andExpect(jsonPath("$.error").value("Insufficient points"));
    }

    @Test
    void getUnknownAccountReturns404() throws Exception {
        mockMvc.perform(get("/api/rewards/accounts/no-such-id"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").value("Reward account not found"));
    }

    @Test
    void invalidEarnReturns400() throws Exception {
        String id = createAccount();
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"points":0,"activity":"COMPLETED_CLIENT_VISIT"}"""))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("Validation failed"));
    }

    @Test
    void summaryEndpointReportsTotals() throws Exception {
        MvcResult before = mockMvc.perform(get("/api/rewards/summary"))
                .andExpect(status().isOk()).andReturn();
        int totalBefore = Integer.parseInt(before.getResponse().getContentAsString()
                .split("\"totalAccounts\":")[1].split(",")[0]);
        createAccount();
        mockMvc.perform(get("/api/rewards/summary"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalAccounts").value(totalBefore + 1));
    }
}
