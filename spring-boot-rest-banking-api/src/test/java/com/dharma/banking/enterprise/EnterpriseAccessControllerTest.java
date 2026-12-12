package com.dharma.banking.enterprise;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

// Own context with a raised rate limit: the shared 100/min limiter otherwise
// trips unrelated MockMvc tests when this class adds its requests.
@SpringBootTest(properties = "app.rate-limit.per-minute=10000")
@AutoConfigureMockMvc
class EnterpriseAccessControllerTest {

    @Autowired
    private MockMvc mockMvc;

    private String token(String scopes) {
        return "Bearer demo." + (Instant.now().getEpochSecond() + 600) + "." + scopes;
    }

    @Test
    void validHeadersReturn200() throws Exception {
        mockMvc.perform(post("/api/enterprise/access-check")
                        .header("X-Principal", "dharma@EXAMPLE.COM")
                        .header("Authorization", token("accounts.read"))
                        .header("X-Correlation-Id", UUID.randomUUID().toString()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.allowed").value(true))
                .andExpect(jsonPath("$.realm").value("EXAMPLE.COM"));
    }

    @Test
    void missingHeadersReturn401() throws Exception {
        mockMvc.perform(post("/api/enterprise/access-check"))
                .andExpect(status().isUnauthorized())
                .andExpect(jsonPath("$.allowed").value(false));
    }

    @Test
    void wrongScopeReturns403() throws Exception {
        mockMvc.perform(post("/api/enterprise/access-check")
                        .header("X-Principal", "dharma@EXAMPLE.COM")
                        .header("Authorization", token("accounts.write"))
                        .header("X-Correlation-Id", UUID.randomUUID().toString()))
                .andExpect(status().isForbidden());
    }

    @Test
    void decisionsAreAuditedWithoutTheToken() throws Exception {
        String correlationId = UUID.randomUUID().toString();
        mockMvc.perform(post("/api/enterprise/access-check")
                        .header("X-Principal", "auditor@EXAMPLE.COM")
                        .header("Authorization", token("accounts.read"))
                        .header("X-Correlation-Id", correlationId))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/enterprise/access-events"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.correlationId == '" + correlationId + "')].allowed")
                        .value(true));
    }
}
