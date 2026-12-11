package com.dharma.banking.legal;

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
class LegalContractControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private String createContract(String reference, String key) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/legal-contracts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"matterReference\":\"" + reference + "\","
                                + "\"title\":\"Synthetic agreement\","
                                + "\"clauses\":["
                                + "{\"heading\":\"Confidentiality\",\"text\":\"Protect confidential data.\"},"
                                + "{\"heading\":\"Termination\",\"text\":\"Terminate with notice.\"}],"
                                + "\"idempotencyKey\":\"" + key + "\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("DRAFT")))
                .andReturn();
        return result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void createThenAdvanceWorkflow() throws Exception {
        String id = createContract("CTRL-MATTER-1", "legal-ctrl-1");
        mockMvc.perform(post("/api/legal-contracts/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"IN_REVIEW\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("IN_REVIEW")));
        mockMvc.perform(get("/api/legal-contracts/" + id + "/events"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", hasSize(2)));
    }

    @Test
    void illegalTransitionReturns400() throws Exception {
        String id = createContract("CTRL-MATTER-2", "legal-ctrl-2");
        mockMvc.perform(post("/api/legal-contracts/" + id + "/advance")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"toStatus\":\"EXECUTED\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void anomaliesEndpointFlagsMissingClauses() throws Exception {
        String id = createContract("CTRL-MATTER-3", "legal-ctrl-3");
        mockMvc.perform(get("/api/legal-contracts/" + id + "/anomalies"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.complete", is(false)))
                .andExpect(jsonPath("$.missingClauseFamilies", hasSize(2)));
    }

    @Test
    void searchEndpointRanksClauseHits() throws Exception {
        createContract("CTRL-MATTER-4", "legal-ctrl-4");
        mockMvc.perform(get("/api/legal-contracts/search").param("q", "confidentiality"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].heading", is("Confidentiality")));
    }

    @Test
    void unknownContractReturns404() throws Exception {
        mockMvc.perform(get("/api/legal-contracts/no-such-id"))
                .andExpect(status().isNotFound());
    }

    @Test
    void blankMatterReferenceReturns400() throws Exception {
        mockMvc.perform(post("/api/legal-contracts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"matterReference\":\"\",\"title\":\"x\","
                                + "\"clauses\":[{\"heading\":\"H\",\"text\":\"T\"}]}"))
                .andExpect(status().isBadRequest());
    }
}
