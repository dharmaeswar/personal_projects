package com.dharma.banking.pharmacy;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.dto.CreateDispensingOrderRequest;
import com.dharma.banking.dto.DispensingOrderResponse;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class DispensingOrderServiceTest {
    private DispensingOrderService service;

    @BeforeEach
    void setUp() {
        service = new DispensingOrderService();
    }

    private CreateDispensingOrderRequest request(String reference, String key) {
        CreateDispensingOrderRequest request = new CreateDispensingOrderRequest();
        request.setOrderReference(reference);
        request.setDrugName("Technetium-99m Sestamibi");
        request.setDoseActivityMbq(new BigDecimal("740.00"));
        request.setQuantity(2);
        request.setDestinationSite("Dublin Nuclear Pharmacy");
        request.setIdempotencyKey(key);
        return request;
    }

    @Test
    void createOrderStartsReceived() {
        DispensingOrderResponse order = service.createOrder(request("ORD-001", "key-1"));
        assertEquals("RECEIVED", order.getStatus());
        assertEquals("ORD-001", order.getOrderReference());
        assertEquals(new BigDecimal("740.00"), order.getDoseActivityMbq());
    }

    @Test
    void fullLifecycleReachesDispatched() {
        DispensingOrderResponse order = service.createOrder(request("ORD-002", "key-2"));
        order = service.advanceOrder(order.getId(), DispensingOrder.Status.PREPARED);
        assertEquals("PREPARED", order.getStatus());
        order = service.advanceOrder(order.getId(), DispensingOrder.Status.QA_RELEASED);
        assertEquals("QA_RELEASED", order.getStatus());
        order = service.advanceOrder(order.getId(), DispensingOrder.Status.DISPATCHED);
        assertEquals("DISPATCHED", order.getStatus());
    }

    @Test
    void skippingAStageIsRejected() {
        DispensingOrderResponse order = service.createOrder(request("ORD-003", "key-3"));
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceOrder(order.getId(), DispensingOrder.Status.QA_RELEASED));
        assertEquals("RECEIVED", service.getOrder(order.getId()).getStatus());
    }

    @Test
    void dispatchBeforeQaReleaseIsRejected() {
        DispensingOrderResponse order = service.createOrder(request("ORD-004", "key-4"));
        service.advanceOrder(order.getId(), DispensingOrder.Status.PREPARED);
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceOrder(order.getId(), DispensingOrder.Status.DISPATCHED));
    }

    @Test
    void cancelFromReceivedAndPreparedOnly() {
        DispensingOrderResponse first = service.createOrder(request("ORD-005", "key-5"));
        assertEquals("CANCELLED",
                service.advanceOrder(first.getId(), DispensingOrder.Status.CANCELLED).getStatus());
        DispensingOrderResponse second = service.createOrder(request("ORD-006", "key-6"));
        service.advanceOrder(second.getId(), DispensingOrder.Status.PREPARED);
        service.advanceOrder(second.getId(), DispensingOrder.Status.QA_RELEASED);
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceOrder(second.getId(), DispensingOrder.Status.CANCELLED));
    }

    @Test
    void dispatchedOrderIsTerminal() {
        DispensingOrderResponse order = service.createOrder(request("ORD-007", "key-7"));
        service.advanceOrder(order.getId(), DispensingOrder.Status.PREPARED);
        service.advanceOrder(order.getId(), DispensingOrder.Status.QA_RELEASED);
        service.advanceOrder(order.getId(), DispensingOrder.Status.DISPATCHED);
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceOrder(order.getId(), DispensingOrder.Status.CANCELLED));
    }

    @Test
    void idempotentReplayCreatesOneOrder() {
        DispensingOrderResponse first = service.createOrder(request("ORD-008", "key-8"));
        DispensingOrderResponse replay = service.createOrder(request("ORD-008", "key-8"));
        assertEquals(first.getId(), replay.getId());
        assertEquals(1, service.listOrders(null).size());
    }

    @Test
    void unknownOrderThrowsNotFound() {
        assertThrows(DispensingOrderNotFoundException.class, () -> service.getOrder("missing"));
        assertThrows(DispensingOrderNotFoundException.class, () -> service.eventsFor("missing"));
    }

    @Test
    void eventsRecordEveryTransitionInOrder() {
        DispensingOrderResponse order = service.createOrder(request("ORD-009", "key-9"));
        service.advanceOrder(order.getId(), DispensingOrder.Status.PREPARED);
        service.advanceOrder(order.getId(), DispensingOrder.Status.QA_RELEASED);
        List<DispensingOrderEvent> events = service.eventsFor(order.getId());
        assertEquals(3, events.size());
        assertEquals("ORDER_CREATED", events.get(0).getType());
        assertEquals("ORDER_PREPARED", events.get(1).getType());
        assertEquals("ORDER_QA_RELEASED", events.get(2).getType());
        assertTrue(events.stream().allMatch(event -> event.partitionKey().equals(order.getId())));
    }

    @Test
    void listFiltersByStatus() {
        DispensingOrderResponse first = service.createOrder(request("ORD-010", "key-10"));
        service.createOrder(request("ORD-011", "key-11"));
        service.advanceOrder(first.getId(), DispensingOrder.Status.PREPARED);
        assertEquals(1, service.listOrders("PREPARED").size());
        assertEquals(2, service.listOrders(null).size());
        assertEquals(0, service.listOrders("DISPATCHED").size());
    }
}
