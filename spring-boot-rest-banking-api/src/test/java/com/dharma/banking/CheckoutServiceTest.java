package com.dharma.banking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.dto.AddCartItemRequest;
import com.dharma.banking.dto.CartResponse;
import com.dharma.banking.dto.CheckoutRequest;
import com.dharma.banking.dto.CreateAccountRequest;
import com.dharma.banking.dto.OrderResponse;
import com.dharma.banking.repository.InMemoryAccountRepository;
import com.dharma.banking.service.AccountService;
import com.dharma.banking.service.CheckoutService;
import com.dharma.banking.service.PaymentService;
import java.math.BigDecimal;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class CheckoutServiceTest {
    private CheckoutService service;
    private InMemoryAccountRepository repository;

    @BeforeEach
    void setUp() {
        repository = new InMemoryAccountRepository();
        service = new CheckoutService(new PaymentService(repository));
    }

    private String createAccount(String balance) {
        CreateAccountRequest request = new CreateAccountRequest();
        request.setOwnerName("Ada Lovelace");
        request.setAccountType("CHECKING");
        request.setOpeningBalance(new BigDecimal(balance));
        return new AccountService(repository).createAccount(request).getId();
    }

    private String createCartWithItems() {
        CartResponse cart = service.createCart("USD");
        service.addItem(cart.getId(), item("SKU-001", "Vitamins", "12.50", 2));
        service.addItem(cart.getId(), item("SKU-002", "Bandages", "4.99", 1));
        return cart.getId();
    }

    private AddCartItemRequest item(String sku, String name, String price, int qty) {
        AddCartItemRequest request = new AddCartItemRequest();
        request.setSku(sku);
        request.setName(name);
        request.setUnitPrice(new BigDecimal(price));
        request.setQuantity(qty);
        return request;
    }

    private CheckoutRequest checkoutRequest(String cartId, String accountId,
            String method, String key) {
        CheckoutRequest request = new CheckoutRequest();
        request.setCartId(cartId);
        request.setAccountId(accountId);
        request.setCurrency("USD");
        request.setPaymentMethod(method);
        request.setIdempotencyKey(key);
        return request;
    }

    @Test
    void cartSubtotalSumsLineTotals() {
        String cartId = createCartWithItems();
        CartResponse cart = service.getCart(cartId);
        assertEquals(new BigDecimal("29.99"), cart.getSubtotal());
        assertEquals(2, cart.getItems().size());
    }

    @Test
    void addingSameSkuMergesLines() {
        CartResponse cart = service.createCart("USD");
        service.addItem(cart.getId(), item("SKU-001", "Vitamins", "12.50", 1));
        service.addItem(cart.getId(), item("SKU-001", "Vitamins", "12.50", 2));
        CartResponse updated = service.getCart(cart.getId());
        assertEquals(1, updated.getItems().size());
        assertEquals(3, updated.getItems().get(0).getQuantity());
        assertEquals(new BigDecimal("37.50"), updated.getSubtotal());
    }

    @Test
    void quantityBelowOneIsRejected() {
        CartResponse cart = service.createCart("USD");
        assertThrows(IllegalArgumentException.class,
                () -> service.addItem(cart.getId(), item("SKU-001", "Vitamins", "12.50", 0)));
    }

    @Test
    void unknownCartIsRejected() {
        assertThrows(IllegalArgumentException.class,
                () -> service.addItem("no-such-cart", item("SKU-001", "Vitamins", "12.50", 1)));
    }

    @Test
    void cardCheckoutPlacesOrderAndHoldsFunds() {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        CheckoutRequest request = checkoutRequest(cartId, accountId, "CARD", "key-1");
        request.setCardNumber("5555555555554444");
        OrderResponse order = service.checkout(request);
        assertEquals("PLACED", order.getStatus());
        assertEquals(new BigDecimal("29.99"), order.getTotal());
        assertEquals("**** **** **** 4444", order.getPaymentRef());
        assertEquals(new BigDecimal("70.01"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void walletCheckoutPlacesOrderWithoutCard() {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        CheckoutRequest request = checkoutRequest(cartId, accountId, "WALLET", "key-2");
        request.setWalletId("wallet_token_9876");
        OrderResponse order = service.checkout(request);
        assertEquals("PLACED", order.getStatus());
        assertEquals("wallet_...9876", order.getPaymentRef());
    }

    @Test
    void checkoutDeclinesWhenFundsAreShort() {
        String accountId = createAccount("10.00");
        String cartId = createCartWithItems();
        CheckoutRequest request = checkoutRequest(cartId, accountId, "CARD", "key-3");
        request.setCardNumber("4111111111111111");
        OrderResponse order = service.checkout(request);
        assertEquals("PAYMENT_DECLINED", order.getStatus());
        assertEquals(new BigDecimal("10.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void checkoutWithUnknownNetworkDeclines() {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        CheckoutRequest request = checkoutRequest(cartId, accountId, "CARD", "key-4");
        request.setCardNumber("6011111111111117");
        OrderResponse order = service.checkout(request);
        assertEquals("PAYMENT_DECLINED", order.getStatus());
    }

    @Test
    void replayedIdempotencyKeyReturnsOriginalOrder() {
        String accountId = createAccount("100.00");
        String cartId = createCartWithItems();
        CheckoutRequest request = checkoutRequest(cartId, accountId, "CARD", "key-5");
        request.setCardNumber("5555555555554444");
        OrderResponse first = service.checkout(request);
        OrderResponse replay = service.checkout(request);
        assertEquals(first.getId(), replay.getId());
        assertEquals(new BigDecimal("70.01"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void emptyCartCheckoutIsRejected() {
        String accountId = createAccount("100.00");
        CartResponse cart = service.createCart("USD");
        CheckoutRequest request = checkoutRequest(cart.getId(), accountId, "CARD", "key-6");
        request.setCardNumber("5555555555554444");
        assertThrows(IllegalArgumentException.class, () -> service.checkout(request));
    }

    @Test
    void cardCheckoutWithoutCardNumberIsRejected() {
        String accountId = createAccount("100.00");
        CheckoutRequest request = checkoutRequest(createCartWithItems(), accountId, "CARD", "key-7");
        assertThrows(IllegalArgumentException.class, () -> service.checkout(request));
    }

    @Test
    void walletCheckoutWithoutWalletIdIsRejected() {
        String accountId = createAccount("100.00");
        CheckoutRequest request = checkoutRequest(createCartWithItems(), accountId, "WALLET", "key-8");
        assertThrows(IllegalArgumentException.class, () -> service.checkout(request));
    }

    @Test
    void currencyMismatchIsRejected() {
        String accountId = createAccount("100.00");
        CheckoutRequest request = checkoutRequest(createCartWithItems(), accountId, "CARD", "key-9");
        request.setCurrency("EUR");
        request.setCardNumber("5555555555554444");
        assertThrows(IllegalArgumentException.class, () -> service.checkout(request));
    }

    @Test
    void captureSettlesPlacedOrder() {
        String accountId = createAccount("100.00");
        CheckoutRequest request = checkoutRequest(createCartWithItems(), accountId, "CARD", "key-10");
        request.setCardNumber("5555555555554444");
        OrderResponse order = service.checkout(request);
        OrderResponse captured = service.captureOrder(order.getId());
        assertEquals("COMPLETED", captured.getStatus());
        assertEquals(new BigDecimal("70.01"),
                repository.findById(accountId).orElseThrow().getBalance());
    }

    @Test
    void captureOfDeclinedOrderIsRejected() {
        String accountId = createAccount("10.00");
        CheckoutRequest request = checkoutRequest(createCartWithItems(), accountId, "CARD", "key-11");
        request.setCardNumber("4111111111111111");
        OrderResponse order = service.checkout(request);
        assertEquals("PAYMENT_DECLINED", order.getStatus());
        assertThrows(IllegalStateException.class, () -> service.captureOrder(order.getId()));
    }

    @Test
    void unknownOrderIsRejected() {
        assertThrows(IllegalArgumentException.class, () -> service.getOrder("no-such-order"));
        assertTrue(service.getCart(createCartWithItems()).getItems().size() == 2);
    }
}
