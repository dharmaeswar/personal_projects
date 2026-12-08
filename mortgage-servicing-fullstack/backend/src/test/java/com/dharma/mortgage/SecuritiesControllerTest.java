package com.dharma.mortgage;

import java.time.LocalDate;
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
class SecuritiesControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private static final String NEW_HOLDING = """
            {"accountId":"CUST-7007","cusip":"037833100","securityName":"Demo Security",
             "assetClass":"EQUITY","quantity":100,"marketValue":25410.50}""";

    private String createHolding() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/securities/holdings")
                        .contentType(MediaType.APPLICATION_JSON).content(NEW_HOLDING))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.accountId").value("CUST-7007"))
                .andExpect(jsonPath("$.marketValue").value(25410.50))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void createAndFetchHoldingThroughTheApi() throws Exception {
        String id = createHolding();
        mockMvc.perform(get("/api/securities/holdings/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.cusip").value("037833100"))
                .andExpect(jsonPath("$.assetClass").value("EQUITY"));
    }

    @Test
    void shortCusipIsRejectedByTheApi() throws Exception {
        String bad = """
                {"accountId":"CUST-7007","cusip":"03783","securityName":"Demo Security",
                 "assetClass":"EQUITY","quantity":100,"marketValue":25410.50}""";
        mockMvc.perform(post("/api/securities/holdings")
                        .contentType(MediaType.APPLICATION_JSON).content(bad))
                .andExpect(status().isBadRequest());
    }

    @Test
    void settlementLifecycleThroughTheApi() throws Exception {
        String holdingId = createHolding();
        String date = LocalDate.now().plusDays(2).toString();
        String settlement = "{\"holdingId\":\"" + holdingId + "\",\"quantity\":40,"
                + "\"settlementDate\":\"" + date + "\"}";
        MvcResult result = mockMvc.perform(post("/api/securities/settlements")
                        .contentType(MediaType.APPLICATION_JSON).content(settlement))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("PENDING"))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        String settlementId = body.split("\"id\":\"")[1].split("\"")[0];

        mockMvc.perform(post("/api/securities/settlements/" + settlementId + "/settle"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("SETTLED"));

        mockMvc.perform(post("/api/securities/settlements/" + settlementId + "/settle"))
                .andExpect(status().isConflict());
    }

    @Test
    void oversizedSettlementIsRejectedByTheApi() throws Exception {
        String holdingId = createHolding();
        String date = LocalDate.now().plusDays(2).toString();
        String settlement = "{\"holdingId\":\"" + holdingId + "\",\"quantity\":9999,"
                + "\"settlementDate\":\"" + date + "\"}";
        mockMvc.perform(post("/api/securities/settlements")
                        .contentType(MediaType.APPLICATION_JSON).content(settlement))
                .andExpect(status().isBadRequest());
    }

    @Test
    void corporateActionLifecycleThroughTheApi() throws Exception {
        String deadline = LocalDate.now().plusDays(10).toString();
        String action = "{\"cusip\":\"037833100\",\"actionType\":\"DIVIDEND\","
                + "\"electionDeadline\":\"" + deadline + "\"}";
        MvcResult result = mockMvc.perform(post("/api/securities/corporate-actions")
                        .contentType(MediaType.APPLICATION_JSON).content(action))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("ANNOUNCED"))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        String actionId = body.split("\"id\":\"")[1].split("\"")[0];

        mockMvc.perform(post("/api/securities/corporate-actions/" + actionId
                        + "/open-election"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("ELECTION_OPEN"));

        mockMvc.perform(post("/api/securities/corporate-actions/" + actionId
                        + "/process"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("PROCESSED"));
    }
}
