package com.dharma.pbm;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
class ClaimControllerTest {

    @Autowired
    private MockMvc mockMvc;

    private static final String VALID_CLAIM = """
            {"claimId":"C-101","memberId":"M1001","ndc":"00093005301",
             "quantity":30,"daysSupply":30,"amount":126.00,"fillDate":"2026-06-15"}""";

    @Test
    void submitValidClaimReturns201Approved() throws Exception {
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(VALID_CLAIM))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("APPROVED"))
                .andExpect(jsonPath("$.claimId").value("C-101"));
    }

    @Test
    void submitDuplicateClaimReturns409() throws Exception {
        String claim = """
                {"claimId":"C-106","memberId":"M1001","ndc":"00093005301",
                 "quantity":30,"daysSupply":30,"amount":126.00,"fillDate":"2026-06-15"}""";
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(claim))
                .andExpect(status().isCreated());
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(claim))
                .andExpect(status().isConflict());
    }

    @Test
    void submitIneligibleClaimReturns201Denied() throws Exception {
        String claim = """
                {"claimId":"C-102","memberId":"M1003","ndc":"00093005301",
                 "quantity":30,"daysSupply":30,"amount":126.00,"fillDate":"2026-12-15"}""";
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(claim))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("DENIED"))
                .andExpect(jsonPath("$.decisionReason").value("Member not eligible on fill date"));
    }

    @Test
    void submitShortNdcReturns400() throws Exception {
        String claim = """
                {"claimId":"C-103","memberId":"M1001","ndc":"12345",
                 "quantity":30,"daysSupply":30,"amount":126.00,"fillDate":"2026-06-15"}""";
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(claim))
                .andExpect(status().isBadRequest());
    }

    @Test
    void submitDaysSupplyOver90Returns400() throws Exception {
        String claim = """
                {"claimId":"C-104","memberId":"M1001","ndc":"00093005301",
                 "quantity":30,"daysSupply":120,"amount":126.00,"fillDate":"2026-06-15"}""";
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(claim))
                .andExpect(status().isBadRequest());
    }

    @Test
    void getUnknownClaimReturns404() throws Exception {
        mockMvc.perform(get("/api/claims/C-999"))
                .andExpect(status().isNotFound());
    }

    @Test
    void responseNeverCarriesMemberId() throws Exception {
        mockMvc.perform(post("/api/claims")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"claimId":"C-105","memberId":"M1001","ndc":"00071015523",
                                 "quantity":30,"daysSupply":30,"amount":262.50,"fillDate":"2026-06-15"}"""))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.memberId").doesNotExist());
    }
}
