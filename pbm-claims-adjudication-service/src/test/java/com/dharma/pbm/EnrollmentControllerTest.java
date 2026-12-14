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
class EnrollmentControllerTest {
    private static final String TOKEN = "Bearer demo-bearer-token";
    private static final String SCOPE = "claims:adjudicate";

    @Autowired
    private MockMvc mockMvc;

    private String electJson(String plan, String tier, String electionDate) {
        return """
                {"memberRef":"MBR-200002","planCode":"%s","tier":"%s",
                 "electionDate":"%s","effectiveDate":"2027-01-01"}
                """.formatted(plan, tier, electionDate);
    }

    @Test
    void electReturns201WithPremiumSplit() throws Exception {
        mockMvc.perform(post("/api/enrollments")
                        .header("Authorization", TOKEN)
                        .header("X-Token-Scope", SCOPE)
                        .header("X-Idempotency-Key", "ctrl-enroll-1")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(electJson("DISABILITY", "FAMILY", "2026-11-15")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("ELECTED"))
                .andExpect(jsonPath("$.premium.employeeMonthlyCents").value(5460))
                .andExpect(jsonPath("$.memberRefMasked").value("****0002"));
    }

    @Test
    void electionOutsideWindowReturnsRejected() throws Exception {
        mockMvc.perform(post("/api/enrollments")
                        .header("Authorization", TOKEN)
                        .header("X-Token-Scope", SCOPE)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(electJson("LIFE", "EMPLOYEE_ONLY", "2026-12-05")))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("REJECTED"))
                .andExpect(jsonPath("$.rejectionReason").value("OUTSIDE_ENROLLMENT_WINDOW"));
    }

    @Test
    void plansListReturnsSeededCatalog() throws Exception {
        mockMvc.perform(get("/api/enrollment-plans").header("Authorization", TOKEN))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(4));
    }

    @Test
    void unknownEnrollmentIs404() throws Exception {
        mockMvc.perform(get("/api/enrollments/nope").header("Authorization", TOKEN))
                .andExpect(status().isNotFound());
    }
}
