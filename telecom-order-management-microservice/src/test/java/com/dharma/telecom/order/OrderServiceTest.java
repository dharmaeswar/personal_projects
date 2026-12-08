package com.dharma.telecom.order;

import com.dharma.telecom.order.model.Order;
import com.dharma.telecom.order.model.OrderLine;
import com.dharma.telecom.order.model.OrderStatus;
import com.dharma.telecom.order.service.CatalogCache;
import com.dharma.telecom.order.service.CircuitBreaker;
import com.dharma.telecom.order.service.LatencyRecorder;
import com.dharma.telecom.order.service.OrderService;
import com.dharma.telecom.order.service.SimulatedProvisioningClient;
import com.dharma.telecom.order.service.TriageService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Duration;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class OrderServiceTest {

    private OrderService service;
    private SimulatedProvisioningClient provisioning;
    private CircuitBreaker breaker;
    private TriageService triage;

    @BeforeEach
    void setUp() {
        provisioning = new SimulatedProvisioningClient();
        breaker = new CircuitBreaker(3, Duration.ofSeconds(30));
        triage = new TriageService();
        service = new OrderService(new CatalogCache(), provisioning, breaker,
                triage, new LatencyRecorder(), millis -> {
                });
    }

    private static List<OrderLine> lines(String planCode) {
        return List.of(new OrderLine(planCode, 5, new BigDecimal("45.00")));
    }

    @Test
    void happyPathFulfillsOrder() {
        Order order = service.createOrder("CUST-1", lines("BIZ-UNLTD"), "key-1");
        assertEquals(OrderStatus.CREATED, order.getStatus());
        Order processed = service.processOrder(order.getId());
        assertEquals(OrderStatus.FULFILLED, processed.getStatus());
        assertEquals(new BigDecimal("225.00"), processed.totalAmount());
        assertEquals(1, processed.getProvisionAttempts());
    }

    @Test
    void idempotentReplayReturnsSameOrder() {
        Order first = service.createOrder("CUST-1", lines("BIZ-UNLTD"), "key-dup");
        Order replay = service.createOrder("CUST-1", lines("BIZ-UNLTD"), "key-dup");
        assertEquals(first.getId(), replay.getId());
        assertEquals(1, service.totalOrders());
    }

    @Test
    void unknownPlanFailsValidationWithIncident() {
        Order order = service.createOrder("CUST-1", lines("NO-SUCH-PLAN"), null);
        Order processed = service.processOrder(order.getId());
        assertEquals(OrderStatus.FAILED, processed.getStatus());
        assertTrue(processed.getFailureReason().contains("unknown plan code"));
        assertEquals(1, triage.incidentsForOrder(order.getId()).size());
        assertEquals("P3", triage.incidentsForOrder(order.getId()).get(0).getSeverity());
    }

    @Test
    void retiredPlanFailsValidation() {
        Order order = service.createOrder("CUST-1", lines("BIZ-RETIRED"), null);
        assertEquals(OrderStatus.FAILED, service.processOrder(order.getId()).getStatus());
    }

    @Test
    void provisioningRetriesThenSucceeds() {
        provisioning.failNext(2);
        Order order = service.createOrder("CUST-1", lines("BIZ-ESS"), null);
        Order processed = service.processOrder(order.getId());
        assertEquals(OrderStatus.FULFILLED, processed.getStatus());
        assertEquals(3, processed.getProvisionAttempts());
        assertEquals(CircuitBreaker.State.CLOSED, breaker.getState());
    }

    @Test
    void provisioningExhaustsRetriesAndFails() {
        provisioning.setFailAlways(true);
        provisioning.setFailWithTimeout(false);
        Order order = service.createOrder("CUST-1", lines("BIZ-ESS"), null);
        Order processed = service.processOrder(order.getId());
        assertEquals(OrderStatus.FAILED, processed.getStatus());
        assertEquals(3, processed.getProvisionAttempts());
        assertTrue(processed.getFailureReason().contains("after 3 attempts"));
        assertEquals("P1", triage.incidentsForOrder(order.getId()).get(0).getSeverity());
    }

    @Test
    void circuitBreakerOpensAndFailsFast() {
        provisioning.setFailAlways(true);
        Order first = service.createOrder("CUST-1", lines("BIZ-ESS"), null);
        service.processOrder(first.getId());
        assertEquals(CircuitBreaker.State.OPEN, breaker.getState());
        Order second = service.createOrder("CUST-2", lines("BIZ-ESS"), null);
        Order processed = service.processOrder(second.getId());
        assertEquals(OrderStatus.FAILED, processed.getStatus());
        assertEquals(0, processed.getProvisionAttempts());
        assertTrue(processed.getFailureReason().contains("circuit breaker OPEN"));
    }

    @Test
    void failedOrderCanBeRetriedAfterDownstreamRecovers() throws InterruptedException {
        CircuitBreaker shortBreaker = new CircuitBreaker(3, Duration.ofMillis(50));
        OrderService local = new OrderService(new CatalogCache(), provisioning, shortBreaker,
                triage, new LatencyRecorder(), millis -> {
                });
        provisioning.setFailAlways(true);
        Order order = local.createOrder("CUST-1", lines("BIZ-ESS"), null);
        local.processOrder(order.getId());
        assertEquals(OrderStatus.FAILED, order.getStatus());
        assertEquals(CircuitBreaker.State.OPEN, shortBreaker.getState());
        provisioning.reset();
        Thread.sleep(80); // cooldown elapses; the breaker half-opens on the next call
        Order retried = local.processOrder(order.getId());
        assertEquals(OrderStatus.FULFILLED, retried.getStatus());
        assertEquals(CircuitBreaker.State.CLOSED, shortBreaker.getState());
    }

    @Test
    void cancelOnlyFromCreatedOrFailed() {
        Order order = service.createOrder("CUST-1", lines("BIZ-UNLTD"), null);
        assertEquals(OrderStatus.CANCELLED, service.cancelOrder(order.getId()).getStatus());
        assertThrows(IllegalStateException.class, () -> service.cancelOrder(order.getId()));

        Order fulfilled = service.createOrder("CUST-2", lines("BIZ-UNLTD"), null);
        service.processOrder(fulfilled.getId());
        assertThrows(IllegalStateException.class, () -> service.cancelOrder(fulfilled.getId()));
    }

    @Test
    void processRejectsTerminalOrders() {
        Order order = service.createOrder("CUST-1", lines("BIZ-UNLTD"), null);
        service.processOrder(order.getId());
        assertThrows(IllegalStateException.class, () -> service.processOrder(order.getId()));
    }

    @Test
    void listOrdersPaginates() {
        for (int i = 0; i < 5; i++) {
            service.createOrder("CUST-" + i, lines("BIZ-UNLTD"), "k-" + i);
        }
        assertEquals(3, service.listOrders(0, 3).size());
        assertEquals(2, service.listOrders(1, 3).size());
        assertEquals(0, service.listOrders(2, 3).size());
        assertNotEquals(service.listOrders(0, 3).get(0).getId(),
                service.listOrders(1, 3).get(0).getId());
    }

    @Test
    void unknownOrderThrows() {
        assertThrows(IllegalArgumentException.class, () -> service.processOrder("missing"));
        assertThrows(IllegalArgumentException.class, () -> service.cancelOrder("missing"));
    }
}
