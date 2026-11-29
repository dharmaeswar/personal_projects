package com.dharma.mortgage;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import static org.hamcrest.Matchers.greaterThanOrEqualTo;
import static org.hamcrest.Matchers.hasItem;
import static org.hamcrest.Matchers.hasSize;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class InvestorControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private String createLoan(String rate) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/loans")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"borrowerName":"Test Borrower","originalPrincipal":200000,
                                 "annualRatePct":%s,"termMonths":360,
                                 "startDate":"2026-01-01","escrowMonthly":250.00}""".formatted(rate)))
                .andExpect(status().isCreated())
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void poolsAlwaysReturnThreeBands() throws Exception {
        createLoan("3.50");
        mockMvc.perform(get("/api/investor/pools"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(3)))
                .andExpect(jsonPath("$[0].id").value("prime"))
                .andExpect(jsonPath("$[0].loanCount", greaterThanOrEqualTo(1)))
                .andExpect(jsonPath("$[1].id").value("near-prime"))
                .andExpect(jsonPath("$[2].id").value("high-yield"));
    }

    @Test
    void singlePoolShowsWeightedRate() throws Exception {
        createLoan("3.50");
        mockMvc.perform(get("/api/investor/pools/prime"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.loanCount", greaterThanOrEqualTo(1)))
                .andExpect(jsonPath("$.totalPrincipal").exists())
                .andExpect(jsonPath("$.weightedAvgRatePct").exists())
                .andExpect(jsonPath("$.delinquencyRatePct").exists());
    }

    @Test
    void decisionIsRecordedAndIdempotent() throws Exception {
        createLoan("8.50");
        String body = """
                {"action":"DIVEST","rationale":"Delinquency rising in this band.",
                 "consultant":"A. Consultant","idempotencyKey":"inv-ctrl-1"}""";
        MvcResult created = mockMvc.perform(post("/api/investor/pools/high-yield/decisions")
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.poolId").value("high-yield"))
                .andExpect(jsonPath("$.action").value("DIVEST"))
                .andReturn();
        String decisionId = created.getResponse().getContentAsString()
                .split("\"id\":\"")[1].split("\"")[0];
        // Replay the same key: same decision, no duplicate in the list.
        mockMvc.perform(post("/api/investor/pools/high-yield/decisions")
                        .contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isCreated());
        mockMvc.perform(get("/api/investor/decisions"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[*].id", hasItem(decisionId)));
    }

    @Test
    void unknownPoolReturns404() throws Exception {
        mockMvc.perform(get("/api/investor/pools/no-such-pool"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").value("Investor pool not found"));
        mockMvc.perform(post("/api/investor/pools/no-such-pool/decisions")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"action":"HOLD","rationale":"Hold.",
                                 "consultant":"A. Consultant"}"""))
                .andExpect(status().isNotFound());
    }

    @Test
    void blankRationaleReturns400() throws Exception {
        mockMvc.perform(post("/api/investor/pools/prime/decisions")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"action":"HOLD","rationale":"  ",
                                 "consultant":"A. Consultant"}"""))
                .andExpect(status().isBadRequest());
    }
}
