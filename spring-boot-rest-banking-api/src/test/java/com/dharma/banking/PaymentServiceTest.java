package com.dharma.banking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.CreateAccountRequest;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.PaymentEvent;
import com.dharma.banking.repository.InMemoryAccountRepository;
import com.dharma.banking.service.PaymentService;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class PaymentServiceTest {
    private PaymentService service;
    private InMemoryAccountRepository repository;

    @BeforeEach
    void setUp() {
        repository = new InMemoryAccountRepository();
        service = new PaymentService(repository);
    }

    private String createAccount(String balance) {
        CreateAccountRequest request = new CreateAccountRequest();
        request.setOwnerName("Ada Lovelace");
        request.setAccountType("CHECKING");
        request.setOpeningBalance(new BigDecimal(balance));
        return new com.dharma.banking.service.AccountService(repository)
                .createAccount(request).getId();
    }

    private AuthorizePaymentRequest authorize(String accountId, String amount, String key) {
        AuthorizePaymentRequest request = new AuthorizePaymentRequest();
        request.setAccountId(accountId);
        request.setAmount(new BigDecimal(amount));
        request.setCurrency("USD");
        request.setMerchant("Corner Grocery");
        request.setIdempotencyKey(key);
        return request;
    }

    @Test
    void authorizeHoldsFundsAndReducesAvailableBalance() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "30.00", "key-1"));
        assertEquals("AUTHORIZED", payment.getStatus());
        assertEquals(new BigDecimal("70.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
        assertEquals(new BigDecimal("100.00"),
                repository.findById(accountId).orElseThrow().getBalance());
    }

    @Test
    void authorizeBeyondAvailableBalanceIsDeclinedWithoutAHold() {
        String accountId = createAccount("50.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "60.00", "key-2"));
        assertEquals("DECLINED", payment.getStatus());
        assertEquals(new BigDecimal("50.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
        assertEquals(new BigDecimal("0.00"),
                repository.findById(accountId).orElseThrow().getHeldAmount());
    }

    @Test
    void secondHoldCountsAgainstTheFirst() {
        String accountId = createAccount("100.00");
        service.authorize(authorize(accountId, "60.00", "key-3"));
        PaymentResponse second = service.authorize(authorize(accountId, "50.00", "key-4"));
        assertEquals("DECLINED", second.getStatus());
    }

    @Test
    void replayedIdempotencyKeyReturnsTheOriginalAuthorization() {
        String accountId = createAccount("100.00");
        PaymentResponse first = service.authorize(authorize(accountId, "20.00", "key-5"));
        PaymentResponse replay = service.authorize(authorize(accountId, "20.00", "key-5"));
        assertEquals(first.getId(), replay.getId());
        assertEquals(new BigDecimal("80.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void captureSettlesTheHoldIntoABalanceDeduction() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "30.00", "key-6"));
        PaymentResponse captured = service.capture(payment.getId());
        assertEquals("CAPTURED", captured.getStatus());
        assertEquals(new BigDecimal("70.00"),
                repository.findById(accountId).orElseThrow().getBalance());
        assertEquals(new BigDecimal("0.00"),
                repository.findById(accountId).orElseThrow().getHeldAmount());
    }

    @Test
    void voidReleasesTheHoldWithoutMovingMoney() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "30.00", "key-7"));
        PaymentResponse voided = service.voidPayment(payment.getId());
        assertEquals("VOIDED", voided.getStatus());
        assertEquals(new BigDecimal("100.00"),
                repository.findById(accountId).orElseThrow().getBalance());
        assertEquals(new BigDecimal("100.00"),
                repository.findById(accountId).orElseThrow().getAvailableBalance());
    }

    @Test
    void captureTwiceIsRejected() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "10.00", "key-8"));
        service.capture(payment.getId());
        assertThrows(IllegalStateException.class, () -> service.capture(payment.getId()));
    }

    @Test
    void voidAfterCaptureIsRejected() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "10.00", "key-9"));
        service.capture(payment.getId());
        assertThrows(IllegalStateException.class, () -> service.voidPayment(payment.getId()));
    }

    @Test
    void outboxRecordsEveryStateChangeInOrder() {
        String accountId = createAccount("100.00");
        PaymentResponse first = service.authorize(authorize(accountId, "10.00", "key-10"));
        PaymentResponse second = service.authorize(authorize(accountId, "200.00", "key-11"));
        service.capture(first.getId());
        List<PaymentEvent> events = service.listEvents();
        assertEquals(3, events.size());
        assertEquals("PAYMENT_AUTHORIZED", events.get(0).getType());
        assertEquals("PAYMENT_DECLINED", events.get(1).getType());
        assertEquals("PAYMENT_CAPTURED", events.get(2).getType());
        assertEquals(first.getId(), events.get(0).getPaymentId());
        assertEquals(second.getId(), events.get(1).getPaymentId());
        assertTrue(events.stream().allMatch(e -> e.getId() != null && e.getCreatedAt() != null));
    }

    @Test
    void authorizeOnMissingAccountThrows() {
        assertThrows(com.dharma.banking.service.AccountNotFoundException.class,
                () -> service.authorize(authorize("no-such-account", "10.00", "key-12")));
    }
}
