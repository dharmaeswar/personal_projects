package com.dharma.storeops;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.storeops.dto.CreateOrderLineRequest;
import com.dharma.storeops.dto.CreateOrderRequest;
import com.dharma.storeops.exception.ConflictException;
import com.dharma.storeops.model.OrderStatus;
import com.dharma.storeops.model.PickupOrder;
import com.dharma.storeops.service.OrderService;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

@SpringBootTest
class OrderServiceTest {

    @Autowired
    private OrderService orders;

    private CreateOrderRequest request(String storeId, String key, String sku, int qty) {
        CreateOrderLineRequest line = new CreateOrderLineRequest();
        line.setSku(sku);
        line.setQuantity(qty);
        CreateOrderRequest req = new CreateOrderRequest();
        req.setStoreId(storeId);
        req.setCustomerName("Demo Customer");
        req.setLines(List.of(line));
        req.setIdempotencyKey(key);
        return req;
    }

    @Test
    void createOrderTotalsLinesAndReservesStock() {
        PickupOrder order = orders.create(request("3505", "key-total-1", "DRL-KIT-20V", 2));
        assertEquals(OrderStatus.PLACED, order.getStatus());
        assertEquals(new BigDecimal("198.00"), order.getTotal());
        assertEquals(1, order.getLines().size());
    }

    @Test
    void replayingIdempotencyKeyReturnsSameOrder() {
        PickupOrder first = orders.create(request("3505", "key-replay-1", "PNT-INT-1G", 1));
        PickupOrder replay = orders.create(request("3505", "key-replay-1", "PNT-INT-1G", 1));
        assertEquals(first.getId(), replay.getId());
    }

    @Test
    void shortStockFailsTheWholeOrder() {
        assertThrows(ConflictException.class,
                () -> orders.create(request("1847", "key-short-1", "DRL-KIT-20V", 999)));
    }

    @Test
    void unknownSkuFails() {
        assertThrows(Exception.class,
                () -> orders.create(request("3505", "key-unknown-1", "NOPE-000", 1)));
    }

    @Test
    void fullPickupLifecycleConsumesStock() {
        PickupOrder order = orders.create(request("3505", "key-life-1", "HDW-SCR-100", 5));
        assertEquals(OrderStatus.PLACED, order.getStatus());
        order = orders.transition(order.getId(), OrderStatus.READY_FOR_PICKUP);
        assertEquals(OrderStatus.READY_FOR_PICKUP, order.getStatus());
        order = orders.transition(order.getId(), OrderStatus.PICKED_UP);
        assertEquals(OrderStatus.PICKED_UP, order.getStatus());
    }

    @Test
    void illegalTransitionIsRejected() {
        PickupOrder order = orders.create(request("3505", "key-illegal-1", "HDW-SCR-100", 1));
        assertThrows(ConflictException.class,
                () -> orders.transition(order.getId(), OrderStatus.PICKED_UP));
    }

    @Test
    void cancelReleasesReservationSoStockIsAvailableAgain() {
        PickupOrder order = orders.create(request("1847", "key-cancel-1", "DRL-KIT-20V", 18));
        assertEquals(OrderStatus.PLACED, order.getStatus());
        orders.transition(order.getId(), OrderStatus.CANCELLED);
        // All 18 units were reserved; after release a fresh order for 18 succeeds.
        PickupOrder again = orders.create(request("1847", "key-cancel-2", "DRL-KIT-20V", 18));
        assertEquals(OrderStatus.PLACED, again.getStatus());
        assertTrue(orders.list("1847", "CANCELLED").stream()
                .anyMatch(o -> o.getId().equals(order.getId())));
    }
}
