package com.dharma.banking.service;

import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.Account;
import com.dharma.banking.model.PaymentAuthorization;
import com.dharma.banking.model.PaymentEvent;
import com.dharma.banking.repository.AccountRepository;
import com.dharma.banking.switching.SwitchRouter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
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
 *   <li>When a card number is present, the switch routes by BIN first: a card whose
 *       network is unknown is DECLINED with reason UNSUPPORTED_NETWORK before any
 *       account is touched. No card number means a local account-level authorization.</li>
 *   <li>Logs never include amounts, merchant names, full account ids, or card numbers.</li>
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
    /** Decision counts by network and status, for the switch metrics endpoint. */
    private final Map<String, AtomicInteger> decisionCounts = new ConcurrentHashMap<>();

    public PaymentService(AccountRepository repository) {
        this.repository = repository;
    }

    public PaymentResponse authorize(AuthorizePaymentRequest request) {
        if (request.getIdempotencyKey() != null
                && byIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate authorization replayed from idempotency key");
            return new PaymentResponse(byIdempotencyKey.get(request.getIdempotencyKey()));
        }
        SwitchRouter.Network network = SwitchRouter.route(request.getCardNumber());
        String maskedPan = SwitchRouter.maskPan(request.getCardNumber());
        if (network == SwitchRouter.Network.UNKNOWN) {
            PaymentAuthorization declined = new PaymentAuthorization(request.getAccountId(),
                    request.getAmount(), request.getCurrency(), request.getMerchant(),
                    request.getIdempotencyKey(), PaymentAuthorization.Status.DECLINED,
                    network.name(), maskedPan, "UNSUPPORTED_NETWORK");
            payments.put(declined.getId(), declined);
            if (request.getIdempotencyKey() != null) {
                byIdempotencyKey.put(request.getIdempotencyKey(), declined);
            }
            appendEvent(declined, "PAYMENT_DECLINED");
            countDecision(network, declined.getStatus());
            log.info("Authorization declined: unsupported card network");
            return new PaymentResponse(declined);
        }
        Account account = requireAccount(request.getAccountId());
        PaymentAuthorization payment;
        synchronized (account) {
            if (account.getAvailableBalance().compareTo(request.getAmount()) < 0) {
                payment = new PaymentAuthorization(request.getAccountId(), request.getAmount(),
                        request.getCurrency(), request.getMerchant(), request.getIdempotencyKey(),
                        PaymentAuthorization.Status.DECLINED, network.name(), maskedPan,
                        "INSUFFICIENT_FUNDS");
                log.info("Authorization declined: insufficient available funds");
            } else {
                account.placeHold(request.getAmount());
                payment = new PaymentAuthorization(request.getAccountId(), request.getAmount(),
                        request.getCurrency(), request.getMerchant(), request.getIdempotencyKey(),
                        PaymentAuthorization.Status.AUTHORIZED, network.name(), maskedPan, null);
                log.info("Authorization approved: funds held");
            }
        }
        payments.put(payment.getId(), payment);
        if (request.getIdempotencyKey() != null) {
            byIdempotencyKey.put(request.getIdempotencyKey(), payment);
        }
        appendEvent(payment, payment.getStatus() == PaymentAuthorization.Status.AUTHORIZED
                ? "PAYMENT_AUTHORIZED" : "PAYMENT_DECLINED");
        countDecision(network, payment.getStatus());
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

    /**
     * Investigation view for one account: that account's events in write
     * order, across all of its payments. This is the replay an engineer uses
     * for root-cause analysis — what happened to this account, in order —
     * without scanning the whole outbox. Events for other accounts are never
     * included, and the order is the write order, never re-sorted.
     */
    public synchronized List<PaymentEvent> eventsForAccount(String accountId) {
        List<PaymentEvent> result = new ArrayList<>();
        for (PaymentEvent event : outbox) {
            if (accountId != null && accountId.equals(event.getAccountId())) {
                result.add(event);
            }
        }
        return result;
    }

    /**
     * Lifecycle replay for one payment: authorize -> capture (or void) in
     * write order. A declined authorization replays as a single DECLINED
     * event; an unknown payment id replays as an empty list, never an error,
     * so a lookup for a payment that never existed is distinguishable from
     * a payment with no events.
     */
    public synchronized List<PaymentEvent> eventsForPayment(String paymentId) {
        List<PaymentEvent> result = new ArrayList<>();
        for (PaymentEvent event : outbox) {
            if (paymentId != null && paymentId.equals(event.getPaymentId())) {
                result.add(event);
            }
        }
        return result;
    }

    /**
     * Switch decision counts grouped by network, then by status — the
     * observability view for the switch: how many authorizations each network
     * approved or declined. Replayed idempotency keys are not counted twice.
     */
    public Map<String, Map<String, Integer>> switchMetrics() {
        Map<String, Map<String, Integer>> byNetwork = new HashMap<>();
        decisionCounts.forEach((key, count) -> {
            String[] parts = key.split(":", 2);
            byNetwork.computeIfAbsent(parts[0], k -> new HashMap<>())
                    .put(parts[1], count.get());
        });
        return byNetwork;
    }

    private void countDecision(SwitchRouter.Network network, PaymentAuthorization.Status status) {
        decisionCounts.computeIfAbsent(network.name() + ":" + status.name(),
                k -> new AtomicInteger()).incrementAndGet();
    }

    private synchronized void appendEvent(PaymentAuthorization payment, String type) {
        outbox.add(new PaymentEvent(type, payment.getId(), payment.getAccountId(),
                type + " " + payment.getStatus()));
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
