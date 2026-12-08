package com.dharma.storeops.repository;

import com.dharma.storeops.model.PickupOrder;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Repository;

/** In-memory order store, keyed by order id; idempotency keys indexed separately. */
@Repository
public class OrderRepository {
    private final Map<String, PickupOrder> orders = new LinkedHashMap<>();
    private final Map<String, String> idempotencyIndex = new LinkedHashMap<>();

    public PickupOrder save(PickupOrder order) {
        orders.put(order.getId(), order);
        idempotencyIndex.put(order.getIdempotencyKey(), order.getId());
        return order;
    }

    public Optional<PickupOrder> findById(String id) {
        return Optional.ofNullable(orders.get(id));
    }

    public Optional<PickupOrder> findByIdempotencyKey(String key) {
        String id = idempotencyIndex.get(key);
        return id == null ? Optional.empty() : findById(id);
    }

    public List<PickupOrder> findAll() {
        return new ArrayList<>(orders.values());
    }

    public List<PickupOrder> findByStore(String storeId) {
        return orders.values().stream()
                .filter(o -> o.getStoreId().equals(storeId))
                .toList();
    }
}
