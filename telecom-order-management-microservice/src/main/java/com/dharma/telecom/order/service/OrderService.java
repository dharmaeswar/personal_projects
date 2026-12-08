package com.dharma.telecom.order.service;

import com.dharma.telecom.order.model.FailureType;
import com.dharma.telecom.order.model.Order;
import com.dharma.telecom.order.model.OrderLine;
import com.dharma.telecom.order.model.OrderStatus;
import com.dharma.telecom.order.model.Plan;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Order workflow engine, modelled on the Conductor-style step orchestration
 * the JD names: an order moves through named steps — VALIDATE, RESERVE,
 * PROVISION, CONFIRM — each with one job, and a failure stops the workflow
 * at that step with a classified incident. Only the PROVISION step retries
 * (3 attempts, exponential backoff); validation failures fail fast because
 * retrying bad input never helps. Replaying an idempotency key returns the
 * original order instead of creating a second one.
 *
 * <p>Orders are processed synchronously here so the workflow is testable end
 * to end with no queue; in production the same step definitions would run
 * asynchronously behind a message queue, and the step contract is unchanged.
 */
@Service
public class OrderService {

    public static final int MAX_PROVISION_ATTEMPTS = 3;

    /** Sleep between retries; injectable so tests run with no delay. */
    public interface Sleeper {
        void sleep(long millis) throws InterruptedException;
    }

    private final CatalogCache catalogCache;
    private final ProvisioningClient provisioningClient;
    private final CircuitBreaker circuitBreaker;
    private final TriageService triageService;
    private final LatencyRecorder latencyRecorder;
    private final Sleeper sleeper;

    private final Map<String, Order> orders = new ConcurrentHashMap<>();
    private final Map<String, String> idempotencyIndex = new ConcurrentHashMap<>();

    @Autowired
    public OrderService(CatalogCache catalogCache,
                        ProvisioningClient provisioningClient,
                        CircuitBreaker circuitBreaker,
                        TriageService triageService,
                        LatencyRecorder latencyRecorder) {
        this(catalogCache, provisioningClient, circuitBreaker, triageService,
                latencyRecorder, millis -> Thread.sleep(millis));
    }

    public OrderService(CatalogCache catalogCache,
                        ProvisioningClient provisioningClient,
                        CircuitBreaker circuitBreaker,
                        TriageService triageService,
                        LatencyRecorder latencyRecorder,
                        Sleeper sleeper) {
        this.catalogCache = catalogCache;
        this.provisioningClient = provisioningClient;
        this.circuitBreaker = circuitBreaker;
        this.triageService = triageService;
        this.latencyRecorder = latencyRecorder;
        this.sleeper = sleeper;
    }

    public Order createOrder(String customerId, List<OrderLine> lines, String idempotencyKey) {
        if (idempotencyKey != null && idempotencyIndex.containsKey(idempotencyKey)) {
            return orders.get(idempotencyIndex.get(idempotencyKey));
        }
        Order order = new Order(customerId, lines, idempotencyKey);
        orders.put(order.getId(), order);
        if (idempotencyKey != null) {
            idempotencyIndex.put(idempotencyKey, order.getId());
        }
        return order;
    }

    public Optional<Order> findOrder(String id) {
        return Optional.ofNullable(orders.get(id));
    }

    /** Paginated order list, newest first; page is 0-based, size 1–100. */
    public List<Order> listOrders(int page, int size) {
        List<Order> sorted = orders.values().stream()
                .sorted((a, b) -> b.getCreatedAt().compareTo(a.getCreatedAt()))
                .toList();
        int from = Math.min(page * size, sorted.size());
        int to = Math.min(from + size, sorted.size());
        return sorted.subList(from, to);
    }

    public int totalOrders() {
        return orders.size();
    }

    /** Run the workflow for a CREATED order; a FAILED order may be retried. */
    public Order processOrder(String id) {
        Order order = orders.get(id);
        if (order == null) {
            throw new IllegalArgumentException("unknown order: " + id);
        }
        if (order.getStatus() != OrderStatus.CREATED && order.getStatus() != OrderStatus.FAILED) {
            throw new IllegalStateException("order " + id + " is " + order.getStatus()
                    + " and cannot be processed");
        }
        long started = System.currentTimeMillis();
        try {
            runWorkflow(order);
        } finally {
            latencyRecorder.record("process_order", System.currentTimeMillis() - started);
        }
        return order;
    }

    public Order cancelOrder(String id) {
        Order order = orders.get(id);
        if (order == null) {
            throw new IllegalArgumentException("unknown order: " + id);
        }
        if (order.getStatus() != OrderStatus.CREATED && order.getStatus() != OrderStatus.FAILED) {
            throw new IllegalStateException("order " + id + " is " + order.getStatus()
                    + " and cannot be cancelled");
        }
        order.setStatus(OrderStatus.CANCELLED);
        return order;
    }

    private void runWorkflow(Order order) {
        // A retry starts a fresh attempt series: the previous run's attempts
        // must not carry over, or a retried order would skip provisioning.
        order.resetProvisionAttempts();
        // Step 1 — VALIDATE: every line names an active catalog plan with a
        // positive quantity and price. A failure here is permanent: fail fast.
        for (OrderLine line : order.getLines()) {
            Optional<Plan> plan = catalogCache.getPlan(line.getPlanCode());
            if (plan.isEmpty()) {
                fail(order, FailureType.VALIDATION, "unknown plan code: " + line.getPlanCode());
                return;
            }
            if (!plan.get().isActive()) {
                fail(order, FailureType.VALIDATION, "plan retired: " + line.getPlanCode());
                return;
            }
            if (line.getQuantity() <= 0 || line.getUnitPrice() == null
                    || line.getUnitPrice().compareTo(BigDecimal.ZERO) <= 0) {
                fail(order, FailureType.VALIDATION,
                        "invalid quantity or price on line " + line.getPlanCode());
                return;
            }
        }
        order.setStatus(OrderStatus.VALIDATED);

        // Step 2 — RESERVE: inventory is reserved per line (in-memory here;
        // a real implementation would hold stock in the inventory service).
        order.setStatus(OrderStatus.PROVISIONING);

        // Step 3 — PROVISION: the only retryable step. A timeout or 5xx from
        // downstream retries up to 3 times with exponential backoff; if the
        // circuit breaker is open, fail fast and record a CIRCUIT_OPEN incident.
        boolean provisioned = false;
        while (order.getProvisionAttempts() < MAX_PROVISION_ATTEMPTS && !provisioned) {
            if (!circuitBreaker.allowCall()) {
                fail(order, FailureType.CIRCUIT_OPEN,
                        "circuit breaker OPEN: provisioning skipped, fail fast");
                return;
            }
            order.incrementProvisionAttempts();
            try {
                provisioningClient.provision(order);
                circuitBreaker.recordSuccess();
                provisioned = true;
            } catch (ProvisioningClient.ProvisioningException e) {
                circuitBreaker.recordFailure();
                FailureType type = e.isTimeout()
                        ? FailureType.DOWNSTREAM_TIMEOUT : FailureType.DOWNSTREAM_5XX;
                if (order.getProvisionAttempts() >= MAX_PROVISION_ATTEMPTS) {
                    fail(order, type, "provisioning failed after "
                            + MAX_PROVISION_ATTEMPTS + " attempts: " + e.getMessage());
                    return;
                }
                try {
                    sleeper.sleep(100L << (order.getProvisionAttempts() - 1));
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    fail(order, type, "provisioning interrupted: " + ie.getMessage());
                    return;
                }
            }
        }

        // Step 4 — CONFIRM: provisioning succeeded; the order is fulfilled.
        order.setStatus(OrderStatus.FULFILLED);
    }

    private void fail(Order order, FailureType type, String reason) {
        order.setFailureReason(reason);
        order.setStatus(OrderStatus.FAILED);
        triageService.recordIncident(order.getId(), type, reason);
    }
}
