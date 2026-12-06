package com.dharma.banking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.CreateAccountRequest;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.PaymentEvent;
import com.dharma.banking.repository.InMemoryAccountRepository;
import com.dharma.banking.service.AccountService;
import com.dharma.banking.service.PaymentService;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Event-log replay tests: the per-account and per-payment investigation views
 * added for the Mastercard Senior Software Engineer role (R-287313). The
 * service under test is the same one production code uses; no test doubles
 * stand in for the outbox.
 */
class PaymentEventLogTest {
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
        return new AccountService(repository).createAccount(request).getId();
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
    void eventsForAccountReturnsOnlyThatAccountsEventsInWriteOrder() {
        String first = createAccount("100.00");
        String second = createAccount("100.00");
        PaymentResponse firstPayment = service.authorize(authorize(first, "10.00", "k-a1"));
        service.authorize(authorize(second, "20.00", "k-b1"));
        service.capture(firstPayment.getId());
        service.authorize(authorize(second, "5.00", "k-b2"));

        List<PaymentEvent> events = service.eventsForAccount(first);
        assertEquals(2, events.size());
        assertEquals("PAYMENT_AUTHORIZED", events.get(0).getType());
        assertEquals("PAYMENT_CAPTURED", events.get(1).getType());
        assertEquals(first, events.get(0).getAccountId());
        assertEquals(first, events.get(1).getAccountId());
        assertTrue(events.stream().noneMatch(e -> second.equals(e.getAccountId())));
    }

    @Test
    void eventsForPaymentReplaysTheFullLifecycleInOrder() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "30.00", "k-1"));
        service.capture(payment.getId());

        List<PaymentEvent> events = service.eventsForPayment(payment.getId());
        assertEquals(2, events.size());
        assertEquals("PAYMENT_AUTHORIZED", events.get(0).getType());
        assertEquals("PAYMENT_CAPTURED", events.get(1).getType());
        assertEquals(payment.getId(), events.get(0).getPaymentId());
    }

    @Test
    void eventsForUnknownAccountOrPaymentReturnEmptyLists() {
        String accountId = createAccount("100.00");
        service.authorize(authorize(accountId, "10.00", "k-1"));
        assertTrue(service.eventsForAccount("no-such-account").isEmpty());
        assertTrue(service.eventsForPayment("no-such-payment").isEmpty());
    }

    @Test
    void partitionKeyIsTheAccountIdSoOneAccountsEventsStayOrdered() {
        String accountId = createAccount("100.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "10.00", "k-1"));
        List<PaymentEvent> events = service.eventsForPayment(payment.getId());
        assertEquals(1, events.size());
        assertEquals(accountId, events.get(0).partitionKey());
        assertEquals(accountId, events.get(0).getAccountId());
    }

    @Test
    void declinedAuthorizationStillRecordsAnEventWithTheAccountId() {
        String accountId = createAccount("5.00");
        PaymentResponse payment = service.authorize(authorize(accountId, "50.00", "k-1"));
        assertEquals("DECLINED", payment.getStatus());

        List<PaymentEvent> events = service.eventsForAccount(accountId);
        assertEquals(1, events.size());
        assertEquals("PAYMENT_DECLINED", events.get(0).getType());
        assertEquals(accountId, events.get(0).getAccountId());
        assertEquals(payment.getId(), events.get(0).getPaymentId());
    }
}
