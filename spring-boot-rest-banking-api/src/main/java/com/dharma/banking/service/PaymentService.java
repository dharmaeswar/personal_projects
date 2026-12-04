package com.dharma.banking.service;

import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.Account;
import com.dharma.banking.model.PaymentAuthorization;
import com.dharma.banking.model.PaymentEvent;
import com.dharma.banking.repository.AccountRepository;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Card-payment authorization lifecycle for the Core Payments side of this service:
 * authorize (hold funds) -> capture (settle) or void (release the hold). Rules:
 * <ul>
 *   <li>An authorization that exceeds the account's available balance (balance minus
 *       open holds) is recorded as DECLINED — a decline is a business outcome, not an error.</li>
 *   <li>A repeated idempotency key replays the original authorization instead of
 *       placing a second hold.</li>
 *   <li>Every state change writes an append-only outbox event in the same step, so a
 *       downstream consumer can never miss it. The outbox is in-process; it models the
 *       publish contract a Kafka producer would drain, without claiming a broker.</li>
 *   <li>Only an AUTHORIZED payment can be captured or voided; anything else is rejected.</li>
 *   <li>Logs never include amounts, merchant names, or full account ids.</li>
 * </ul>
 */
@Service
public class PaymentService {
    private static final Logger log = LoggerFactory.getLogger(PaymentService.class);
    private final AccountRepository repository;
    /** payment id -> authorization, kept in memory for this demo. */
    private final Map<String, PaymentAuthorization> payments = new ConcurrentHashMap<>();
    /** idempotencyKey -> original authorization, kept in memory for this demo. */
    private final Map<String, PaymentAuthorization> byIdempotencyKey = new ConcurrentHashMap<>();
    /** Append-only outbox, in write order. */
    private final List<PaymentEvent> outbox = new ArrayList<>();

    public PaymentService(AccountRepository repository) {
        this.repository = repository;
    }

    public PaymentResponse authorize(AuthorizePaymentRequest request) {
        if (request.getIdempotencyKey() != null
                && byIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate authorization replayed from idempotency key");
            return new PaymentResponse(byIdempotencyKey.get(request.getIdempotencyKey()));
        }
        Account account = requireAccount(request.getAccountId());
        PaymentAuthorization payment;
        synchronized (account) {
            if (account.getAvailableBalance().compareTo(request.getAmount()) < 0) {
                payment = new PaymentAuthorization(request.getAccountId(), request.getAmount(),
                        request.getCurrency(), request.getMerchant(), request.getIdempotencyKey(),
                        PaymentAuthorization.Status.DECLINED);
                log.info("Authorization declined: insufficient available funds");
            } else {
                account.placeHold(request.getAmount());
                payment = new PaymentAuthorization(request.getAccountId(), request.getAmount(),
                        request.getCurrency(), request.getMerchant(), request.getIdempotencyKey(),
                        PaymentAuthorization.Status.AUTHORIZED);
                log.info("Authorization approved: funds held");
            }
        }
        payments.put(payment.getId(), payment);
        if (request.getIdempotencyKey() != null) {
            byIdempotencyKey.put(request.getIdempotencyKey(), payment);
        }
        appendEvent(payment, payment.getStatus() == PaymentAuthorization.Status.AUTHORIZED
                ? "PAYMENT_AUTHORIZED" : "PAYMENT_DECLINED");
        return new PaymentResponse(payment);
    }

    public PaymentResponse capture(String paymentId) {
        PaymentAuthorization payment = requirePayment(paymentId);
        Account account = requireAccount(payment.getAccountId());
        synchronized (account) {
            requireAuthorized(payment);
            account.captureHold(payment.getAmount(), "Payment capture");
            payment.setStatus(PaymentAuthorization.Status.CAPTURED);
        }
        appendEvent(payment, "PAYMENT_CAPTURED");
        log.info("Authorization captured");
        return new PaymentResponse(payment);
    }

    public PaymentResponse voidPayment(String paymentId) {
        PaymentAuthorization payment = requirePayment(paymentId);
        Account account = requireAccount(payment.getAccountId());
        synchronized (account) {
            requireAuthorized(payment);
            account.releaseHold(payment.getAmount());
            payment.setStatus(PaymentAuthorization.Status.VOIDED);
        }
        appendEvent(payment, "PAYMENT_VOIDED");
        log.info("Authorization voided");
        return new PaymentResponse(payment);
    }

    public PaymentResponse getPayment(String paymentId) {
        return new PaymentResponse(requirePayment(paymentId));
    }

    /** Outbox events in write order; the list returned is a copy. */
    public synchronized List<PaymentEvent> listEvents() {
        return List.copyOf(outbox);
    }

    private synchronized void appendEvent(PaymentAuthorization payment, String type) {
        outbox.add(new PaymentEvent(type, payment.getId(), type + " " + payment.getStatus()));
    }

    private void requireAuthorized(PaymentAuthorization payment) {
        if (payment.getStatus() != PaymentAuthorization.Status.AUTHORIZED) {
            throw new IllegalStateException(
                    "Payment " + payment.getStatus() + " cannot move to a new state");
        }
    }

    private PaymentAuthorization requirePayment(String paymentId) {
        PaymentAuthorization payment = payments.get(paymentId);
        if (payment == null) {
            throw new IllegalArgumentException("Payment not found: " + paymentId);
        }
        return payment;
    }

    private Account requireAccount(String id) {
        return repository.findById(id).orElseThrow(() -> new AccountNotFoundException(id));
    }
}
