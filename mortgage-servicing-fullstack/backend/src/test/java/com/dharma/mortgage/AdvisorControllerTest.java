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
class AdvisorControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private static final String NEW_CLIENT = """
            {"advisorId":"ADV-1001","clientName":"Demo Client",
             "email":"client@example.com","riskProfile":"MODERATE",
             "totalAssets":250000.00,"accountCount":3}""";

    private String createClient() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/advisor/clients")
                        .contentType(MediaType.APPLICATION_JSON).content(NEW_CLIENT))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.reviewDue").value(true))
                .andExpect(jsonPath("$.totalAssets").value(250000.00))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void createAndFetchClientThroughTheApi() throws Exception {
        String id = createClient();
        mockMvc.perform(get("/api/advisor/clients/" + id))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.advisorId").value("ADV-1001"))
                .andExpect(jsonPath("$.riskProfile").value("MODERATE"))
                .andExpect(jsonPath("$.accountCount").value(3));
    }

    @Test
    void recordingAReviewClearsTheDueFlag() throws Exception {
        String id = createClient();
        mockMvc.perform(post("/api/advisor/clients/" + id + "/review")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reviewDate\":\"" + LocalDate.now() + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.reviewDue").value(false))
                .andExpect(jsonPath("$.lastReviewDate").value(LocalDate.now().toString()));
    }

    @Test
    void futureReviewDateReturns400() throws Exception {
        String id = createClient();
        mockMvc.perform(post("/api/advisor/clients/" + id + "/review")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reviewDate\":\""
                                + LocalDate.now().plusDays(1) + "\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("Invalid request"));
    }

    @Test
    void invalidEmailReturns400() throws Exception {
        mockMvc.perform(post("/api/advisor/clients")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"advisorId":"ADV-1001","clientName":"Demo Client",
                                 "email":"not-an-email","riskProfile":"MODERATE",
                                 "totalAssets":1000.00,"accountCount":1}"""))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("Validation failed"));
    }

    @Test
    void getUnknownClientReturns404() throws Exception {
        mockMvc.perform(get("/api/advisor/clients/no-such-id"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").value("Advisor client not found"));
    }

    @Test
    void bookSummaryCountsClientsAndAssets() throws Exception {
        MvcResult before = mockMvc.perform(get("/api/advisor/book/summary"))
                .andExpect(status().isOk()).andReturn();
        String beforeBody = before.getResponse().getContentAsString();
        int totalBefore = Integer.parseInt(beforeBody
                .split("\"totalClients\":")[1].split(",")[0]);
        int needingBefore = Integer.parseInt(beforeBody
                .split("\"clientsNeedingReview\":")[1].split("}")[0]);
        createClient();
        mockMvc.perform(get("/api/advisor/book/summary"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalClients").value(totalBefore + 1))
                .andExpect(jsonPath("$.clientsNeedingReview").value(needingBefore + 1));
    }
}
