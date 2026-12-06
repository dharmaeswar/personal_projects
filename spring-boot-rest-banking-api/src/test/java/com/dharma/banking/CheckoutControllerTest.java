package com.dharma.banking;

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
class CheckoutControllerTest {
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

    private String createCartWithItems() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/carts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"currency\":\"USD\"}"))
                .andExpect(status().isOk())
                .andReturn();
        String cartId = result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/carts/" + cartId + "/items")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sku\":\"SKU-001\",\"name\":\"Vitamins\",\"unitPrice\":12.50,\"quantity\":2}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.subtotal", is(25.0)));
        mockMvc.perform(post("/api/carts/" + cartId + "/items")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sku\":\"SKU-002\",\"name\":\"Bandages\",\"unitPrice\":4.99,\"quantity\":1}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.subtotal", is(29.99)));
        return cartId;
    }

    @Test
    void cardCheckoutEndToEndThenCapture() throws Exception {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        MvcResult result = mockMvc.perform(post("/api/checkout")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cartId\":\"" + cartId + "\",\"accountId\":\"" + accountId
                                + "\",\"currency\":\"USD\",\"paymentMethod\":\"CARD\","
                                + "\"cardNumber\":\"5555555555554444\",\"idempotencyKey\":\"web-1\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("PLACED")))
                .andExpect(jsonPath("$.total", is(29.99)))
                .andReturn();
        String orderId = result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/checkout/" + orderId + "/capture"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("COMPLETED")));
        mockMvc.perform(get("/api/accounts/" + accountId))
                .andExpect(jsonPath("$.balance", is(70.01)));
    }

    @Test
    void walletCheckoutEndToEnd() throws Exception {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        mockMvc.perform(post("/api/checkout")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cartId\":\"" + cartId + "\",\"accountId\":\"" + accountId
                                + "\",\"currency\":\"USD\",\"paymentMethod\":\"WALLET\","
                                + "\"walletId\":\"wallet_token_9876\",\"idempotencyKey\":\"web-2\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("PLACED")))
                .andExpect(jsonPath("$.paymentRef", is("wallet_...9876")));
    }

    @Test
    void checkoutBeyondBalanceReturnsDeclinedOrder() throws Exception {
        String accountId = createAccount("10.00");
        String cartId = createCartWithItems();
        mockMvc.perform(post("/api/checkout")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"cartId\":\"" + cartId + "\",\"accountId\":\"" + accountId
                                + "\",\"currency\":\"USD\",\"paymentMethod\":\"CARD\","
                                + "\"cardNumber\":\"4111111111111111\",\"idempotencyKey\":\"web-3\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status", is("PAYMENT_DECLINED")));
    }

    @Test
    void invalidQuantityIsRejected() throws Exception {
        MvcResult result = mockMvc.perform(post("/api/carts")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"currency\":\"USD\"}"))
                .andExpect(status().isOk())
                .andReturn();
        String cartId = result.getResponse().getContentAsString().split("\"id\":\"")[1].split("\"")[0];
        mockMvc.perform(post("/api/carts/" + cartId + "/items")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"sku\":\"SKU-001\",\"name\":\"Vitamins\",\"unitPrice\":12.50,\"quantity\":0}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void unknownCartReturnsBadRequest() throws Exception {
        mockMvc.perform(get("/api/carts/no-such-cart"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void unknownOrderReturnsBadRequest() throws Exception {
        mockMvc.perform(get("/api/checkout/no-such-order"))
                .andExpect(status().isBadRequest());
    }
}
