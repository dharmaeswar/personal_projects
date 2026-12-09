package com.dharma.banking.rewards;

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
class RewardControllerTest {
    @Autowired
    private MockMvc mockMvc;

    /** Own rate-limit bucket: the suite shares one default bucket per client. */
    private static final String CLIENT_ID = "rewards-controller-tests";

    private String createAccount(String reference) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/rewards/accounts")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"advisorReference\":\"" + reference + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.pointsBalance", is(0)))
                .andExpect(jsonPath("$.tier", is("BRONZE")))
                .andReturn();
        return result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void earnThenRedeemOverHttp() throws Exception {
        String id = createAccount("ADV-CTRL-001");
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"points\":1200,\"source\":\"NEW_BUSINESS\",\"idempotencyKey\":\"ctrl-earn-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("APPLIED")));
        mockMvc.perform(get("/api/rewards/accounts/" + id).header("X-Client-Id", CLIENT_ID))
                .andExpect(jsonPath("$.pointsBalance", is(1200)))
                .andExpect(jsonPath("$.tier", is("SILVER")));
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/redeem")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"points\":200,\"source\":\"GIFT_CARD\",\"idempotencyKey\":\"ctrl-redeem-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("APPLIED")));
        mockMvc.perform(get("/api/rewards/accounts/" + id).header("X-Client-Id", CLIENT_ID))
                .andExpect(jsonPath("$.pointsBalance", is(1000)));
    }

    @Test
    void redeemPastBalanceReturnsDeclinedOverHttp() throws Exception {
        String id = createAccount("ADV-CTRL-002");
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"points\":50,\"source\":\"NEW_BUSINESS\",\"idempotencyKey\":\"ctrl-earn-2\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/redeem")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"points\":500,\"source\":\"GIFT_CARD\",\"idempotencyKey\":\"ctrl-redeem-2\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("DECLINED")))
                .andExpect(jsonPath("$.reason", is("INSUFFICIENT_POINTS")));
        mockMvc.perform(get("/api/rewards/accounts/" + id).header("X-Client-Id", CLIENT_ID))
                .andExpect(jsonPath("$.pointsBalance", is(50)));
    }

    @Test
    void unknownAccountReturns404() throws Exception {
        mockMvc.perform(get("/api/rewards/accounts/does-not-exist").header("X-Client-Id", CLIENT_ID))
                .andExpect(status().isNotFound());
    }

    @Test
    void batchAccrualOverHttpAppliesAndQuarantines() throws Exception {
        String id = createAccount("ADV-CTRL-003");
        mockMvc.perform(post("/api/rewards/batch-accrual")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"entries\":["
                                + "{\"accountId\":\"" + id + "\",\"points\":400,\"source\":\"NEW_BUSINESS\"},"
                                + "{\"accountId\":\"no-such-account\",\"points\":100,\"source\":\"NEW_BUSINESS\"},"
                                + "{\"accountId\":\"" + id + "\",\"points\":0,\"source\":\"NEW_BUSINESS\"}]}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.entriesReceived", is(3)))
                .andExpect(jsonPath("$.applied", is(1)))
                .andExpect(jsonPath("$.quarantined", is(2)))
                .andExpect(jsonPath("$.totalPointsApplied", is(400)))
                .andExpect(jsonPath("$.clean", is(false)));
        mockMvc.perform(get("/api/rewards/accounts/" + id).header("X-Client-Id", CLIENT_ID))
                .andExpect(jsonPath("$.pointsBalance", is(400)));
    }

    @Test
    void validationErrorsReturn400() throws Exception {
        String id = createAccount("ADV-CTRL-004");
        mockMvc.perform(post("/api/rewards/accounts/" + id + "/earn")
                        .header("X-Client-Id", CLIENT_ID)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"points\":0,\"source\":\"NEW_BUSINESS\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.details", hasSize(1)));
    }
}
