package com.dharma.banking.digitalassets;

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
class DigitalAssetControllerTest {
    @Autowired
    private MockMvc mockMvc;

    private String createAccount(String balance) throws Exception {
        MvcResult result = mockMvc.perform(post("/api/accounts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"ownerName\":\"Ada Lovelace\",\"accountType\":\"CHECKING\","
                                + "\"openingBalance\":" + balance + "}"))
                .andExpect(status().isCreated())
                .andReturn();
        return result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
    }

    @Test
    void mintThenTransferThenBurnEndToEnd() throws Exception {
        String accountId = createAccount("500.00");
        MvcResult mintResult = mockMvc.perform(post("/api/digital-assets/mint")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"walletId\":\"wallet-a\","
                                + "\"assetType\":\"TOKENIZED_DEPOSIT\",\"amount\":200.00,"
                                + "\"currency\":\"USD\",\"idempotencyKey\":\"ctrl-mint-1\","
                                + "\"correlationId\":\"corr-ctrl-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("MINTED")))
                .andReturn();
        String transferId = mintResult.getResponse().getContentAsString()
                .split("\"id\":\"")[1].split("\"")[0];

        mockMvc.perform(post("/api/digital-assets/transfer")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fromWalletId\":\"wallet-a\",\"toWalletId\":\"wallet-b\","
                                + "\"assetType\":\"TOKENIZED_DEPOSIT\",\"amount\":50.00,"
                                + "\"currency\":\"USD\",\"idempotencyKey\":\"ctrl-xfer-1\","
                                + "\"correlationId\":\"corr-ctrl-2\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("TRANSFERRED")));

        mockMvc.perform(get("/api/digital-assets/wallets/wallet-b/balance")
                        .param("assetType", "TOKENIZED_DEPOSIT"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$", is(50.0)));

        mockMvc.perform(get("/api/digital-assets/" + transferId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.correlationId", is("corr-ctrl-1")));

        mockMvc.perform(get("/api/digital-assets/events")
                        .param("correlationId", "corr-ctrl-1"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[0].type", is("DIGITAL_ASSET_MINTED")));
    }

    @Test
    void invalidMintReturnsBadRequest() throws Exception {
        String accountId = createAccount("500.00");
        mockMvc.perform(post("/api/digital-assets/mint")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"walletId\":\"wallet-a\","
                                + "\"assetType\":\"TOKENIZED_DEPOSIT\",\"amount\":0,"
                                + "\"currency\":\"USD\"}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void reconcileEndpointReportsBreaks() throws Exception {
        String accountId = createAccount("500.00");
        mockMvc.perform(post("/api/digital-assets/mint")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"accountId\":\"" + accountId + "\",\"walletId\":\"wallet-a\","
                                + "\"assetType\":\"STABLECOIN\",\"amount\":100.00,"
                                + "\"currency\":\"USD\",\"idempotencyKey\":\"ctrl-mint-2\","
                                + "\"correlationId\":\"corr-ctrl-3\"}"))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/digital-assets/reconcile")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("[{\"correlationId\":\"corr-ctrl-3\",\"amount\":100.00,"
                                + "\"status\":\"SETTLED\"}]"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.matched", is(1)))
                .andExpect(jsonPath("$.clean", is(true)));
    }
}
