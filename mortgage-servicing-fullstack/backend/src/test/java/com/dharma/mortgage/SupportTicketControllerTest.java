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
class SupportTicketControllerTest {
    @Autowired
    private MockMvc mockMvc;

    @Test
    void createTriageAndResolveThroughTheApi() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/support/tickets")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"memberRef\":\"MBR-DEMO-9\","
                                + "\"message\":\"My autopay payment was declined\"}"))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.category").value("PAYMENT"))
                .andExpect(jsonPath("$.status").value("OPEN"))
                .andReturn();
        String id = result.getResponse().getContentAsString()
                .split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/support/tickets/" + id + "/resolve"))
                .andExpect(status().isConflict());
        mockMvc.perform(post("/api/support/tickets/" + id + "/start"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("IN_PROGRESS"));
        mockMvc.perform(post("/api/support/tickets/" + id + "/resolve"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("RESOLVED"));
        mockMvc.perform(get("/api/support/tickets/summary"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.countsByCategory.PAYMENT").exists());
        mockMvc.perform(post("/api/support/tickets")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"memberRef\":\"\",\"message\":\"\"}"))
                .andExpect(status().isBadRequest());
    }
}
