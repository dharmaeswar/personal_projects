package com.dharma.storeops.service;

import com.dharma.storeops.dto.AdjustInventoryRequest;
import com.dharma.storeops.exception.ConflictException;
import com.dharma.storeops.exception.NotFoundException;
import com.dharma.storeops.model.StoreInventory;
import com.dharma.storeops.repository.EventLog;
import com.dharma.storeops.repository.InventoryRepository;
import com.dharma.storeops.repository.ProductRepository;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class InventoryService {
    private final InventoryRepository inventory;
    private final ProductRepository products;
    private final EventLog events;

    public InventoryService(InventoryRepository inventory, ProductRepository products, EventLog events) {
        this.inventory = inventory;
        this.products = products;
        this.events = events;
    }

    public List<StoreInventory> listForStore(String storeId) {
        return inventory.findByStore(storeId);
    }

    public StoreInventory get(String storeId, String sku) {
        return inventory.find(storeId, sku)
                .orElseThrow(() -> new NotFoundException(
                        "no inventory row for store " + storeId + " SKU " + sku));
    }

    /**
     * Adjusts stock. RECEIVE adds units; WRITE_OFF removes them (never below
     * zero); COUNT sets on-hand to an audited count (never below reserved).
     */
    public StoreInventory adjust(String storeId, AdjustInventoryRequest request) {
        products.findBySku(request.getSku())
                .orElseThrow(() -> new NotFoundException("unknown SKU: " + request.getSku()));
        StoreInventory row = inventory.find(storeId, request.getSku())
                .orElse(new StoreInventory(storeId, request.getSku(), 0, 0));
        switch (request.getType()) {
            case RECEIVE -> {
                if (request.getQuantity() <= 0) {
                    throw new IllegalArgumentException("RECEIVE quantity must be positive");
                }
                row.setOnHand(row.getOnHand() + request.getQuantity());
            }
            case WRITE_OFF -> {
                if (request.getQuantity() <= 0) {
                    throw new IllegalArgumentException("WRITE_OFF quantity must be positive");
                }
                if (request.getQuantity() > row.available()) {
                    throw new ConflictException("cannot write off " + request.getQuantity()
                            + " units; only " + row.available() + " available");
                }
                row.setOnHand(row.getOnHand() - request.getQuantity());
            }
            case COUNT -> {
                if (request.getQuantity() < 0) {
                    throw new IllegalArgumentException("COUNT quantity cannot be negative");
                }
                if (request.getQuantity() < row.getReserved()) {
                    throw new ConflictException("counted " + request.getQuantity()
                            + " units but " + row.getReserved() + " are reserved for pickup orders");
                }
                row.setOnHand(request.getQuantity());
            }
        }
        inventory.save(row);
        events.append("STOCK_ADJUSTED", storeId + "|" + request.getSku(),
                request.getType() + " " + request.getQuantity() + " -> onHand "
                        + row.getOnHand() + ", reserved " + row.getReserved());
        return row;
    }

    /** Reserves units for a new pickup order; fails when stock is short. */
    public void reserve(String storeId, String sku, int quantity) {
        StoreInventory row = get(storeId, sku);
        if (row.available() < quantity) {
            throw new ConflictException("insufficient stock for SKU " + sku + " at store "
                    + storeId + ": requested " + quantity + ", available " + row.available());
        }
        row.setReserved(row.getReserved() + quantity);
        inventory.save(row);
    }

    /** Releases a reservation (order cancelled); never drops reserved below zero. */
    public void release(String storeId, String sku, int quantity) {
        StoreInventory row = get(storeId, sku);
        row.setReserved(Math.max(0, row.getReserved() - quantity));
        inventory.save(row);
    }

    /** Consumes a reservation at pickup: on-hand and reserved both drop. */
    public void consume(String storeId, String sku, int quantity) {
        StoreInventory row = get(storeId, sku);
        row.setReserved(Math.max(0, row.getReserved() - quantity));
        row.setOnHand(Math.max(0, row.getOnHand() - quantity));
        inventory.save(row);
    }
}
