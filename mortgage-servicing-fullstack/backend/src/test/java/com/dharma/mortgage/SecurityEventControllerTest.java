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
class SecurityEventControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private static final String NEW_EVENT = """
            {"type":"LOGIN_FAILURE","severity":"MEDIUM","source":"auth-service",
             "detail":"5 failed logins for one account"}""";

    private String recordEvent() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/security/events")
                        .contentType(MediaType.APPLICATION_JSON).content(NEW_EVENT))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.type").value("LOGIN_FAILURE"))
                .andExpect(jsonPath("$.severity").value("MEDIUM"))
                .andExpect(jsonPath("$.acknowledged").value(false))
                .andReturn();
        String body = result.getResponse().getContentAsString();
        return body.split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void recordListAndAcknowledgeThroughTheApi() throws Exception {
        String id = recordEvent();
        mockMvc.perform(get("/api/security/events"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].source").value("auth-service"));
        mockMvc.perform(post("/api/security/events/" + id + "/acknowledge"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.acknowledged").value(true));
        mockMvc.perform(get("/api/security/events/summary"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalEvents").value(1))
                .andExpect(jsonPath("$.unacknowledged").value(0))
                .andExpect(jsonPath("$.countsBySeverity.MEDIUM").value(1));
    }

    @Test
    void severityQueryFiltersTheFeed() throws Exception {
        recordEvent();
        mockMvc.perform(post("/api/security/events")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"type":"SUSPICIOUS_ACTIVITY","severity":"CRITICAL",
                                 "source":"waf","detail":"burst from one address"}"""))
                .andExpect(status().isCreated());
        mockMvc.perform(get("/api/security/events").param("severity", "CRITICAL"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].type").value("SUSPICIOUS_ACTIVITY"));
    }

    @Test
    void invalidEventBodyReturns400() throws Exception {
        mockMvc.perform(post("/api/security/events")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {"type":"LOGIN_FAILURE","severity":"LOW",
                                 "source":"","detail":"missing source"}"""))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("Validation failed"));
    }

    @Test
    void acknowledgeUnknownEventReturns404() throws Exception {
        mockMvc.perform(post("/api/security/events/no-such-event/acknowledge"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error").value("Security event not found"));
    }
}
