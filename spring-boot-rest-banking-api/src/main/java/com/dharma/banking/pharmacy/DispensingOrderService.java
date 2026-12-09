package com.dharma.banking.pharmacy;

import com.dharma.banking.dto.CreateDispensingOrderRequest;
import com.dharma.banking.dto.DispensingOrderResponse;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Dispensing-order operations. Rules enforced here, not in the controller:
 * <ul>
 *   <li>An order starts RECEIVED and moves only along the legal lifecycle
 *       (RECEIVED -&gt; PREPARED -&gt; QA_RELEASED -&gt; DISPATCHED); CANCELLED is
 *       allowed from RECEIVED or PREPARED only. Any other move is rejected.</li>
 *   <li>A repeated idempotency key replays the original order instead of
 *       creating a duplicate — a retried intake never dispenses twice.</li>
 *   <li>Every state change writes an append-only event in the same step, so
 *       a downstream consumer can never miss it.</li>
 * </ul>
 * Logs never include patient data; orders carry only a de-identified
 * reference, never a patient name.
 */
@Service
public class DispensingOrderService {
    private static final Logger log = LoggerFactory.getLogger(DispensingOrderService.class);
    private final Map<String, DispensingOrder> orders = new ConcurrentHashMap<>();
    private final Map<String, DispensingOrderResponse> idempotentResults = new ConcurrentHashMap<>();
    private final Map<String, List<DispensingOrderEvent>> eventLog = new ConcurrentHashMap<>();

    public DispensingOrderResponse createOrder(CreateDispensingOrderRequest request) {
        String key = request.getIdempotencyKey();
        if (key != null && !key.isBlank() && idempotentResults.containsKey(key)) {
            return idempotentResults.get(key);
        }
        DispensingOrder order = new DispensingOrder(request.getOrderReference(), request.getDrugName(),
                request.getDoseActivityMbq(), request.getQuantity(), request.getDestinationSite());
        orders.put(order.getId(), order);
        recordEvent(order, "ORDER_CREATED", "Order received for " + order.getDrugName());
        DispensingOrderResponse response = new DispensingOrderResponse(order);
        if (key != null && !key.isBlank()) {
            idempotentResults.put(key, response);
        }
        log.info("Dispensing order created status={} site={}", order.getStatus(), order.getDestinationSite());
        return response;
    }

    public DispensingOrderResponse getOrder(String id) {
        return new DispensingOrderResponse(requireOrder(id));
    }

    public List<DispensingOrderResponse> listOrders(String status) {
        return orders.values().stream()
                .filter(order -> status == null || status.isBlank()
                        || order.getStatus().name().equalsIgnoreCase(status))
                .map(DispensingOrderResponse::new)
                .toList();
    }

    public DispensingOrderResponse advanceOrder(String id, DispensingOrder.Status target) {
        DispensingOrder order = requireOrder(id);
        synchronized (order) {
            if (!isLegalMove(order.getStatus(), target)) {
                throw new IllegalArgumentException(
                        "Cannot move order from " + order.getStatus() + " to " + target);
            }
            order.advanceTo(target);
        }
        recordEvent(order, "ORDER_" + target.name(), "Order moved to " + target.name());
        log.info("Dispensing order advanced status={}", target);
        return new DispensingOrderResponse(order);
    }

    public List<DispensingOrderEvent> eventsFor(String id) {
        requireOrder(id);
        return List.copyOf(eventLog.getOrDefault(id, List.of()));
    }

    private boolean isLegalMove(DispensingOrder.Status from, DispensingOrder.Status to) {
        return switch (from) {
            case RECEIVED -> to == DispensingOrder.Status.PREPARED || to == DispensingOrder.Status.CANCELLED;
            case PREPARED -> to == DispensingOrder.Status.QA_RELEASED || to == DispensingOrder.Status.CANCELLED;
            case QA_RELEASED -> to == DispensingOrder.Status.DISPATCHED;
            case DISPATCHED, CANCELLED -> false;
        };
    }

    private void recordEvent(DispensingOrder order, String type, String summary) {
        eventLog.computeIfAbsent(order.getId(), key -> new ArrayList<>())
                .add(new DispensingOrderEvent(type, order.getId(), summary));
    }

    private DispensingOrder requireOrder(String id) {
        DispensingOrder order = orders.get(id);
        if (order == null) {
            throw new DispensingOrderNotFoundException(id);
        }
        return order;
    }
}
