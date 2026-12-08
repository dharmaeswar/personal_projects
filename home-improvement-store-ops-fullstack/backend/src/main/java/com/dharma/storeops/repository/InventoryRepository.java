package com.dharma.storeops.repository;

import com.dharma.storeops.model.StoreInventory;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Repository;

/** In-memory per-store inventory. Key is storeId + "|" + sku. */
@Repository
public class InventoryRepository {
    private final Map<String, StoreInventory> rows = new LinkedHashMap<>();

    public InventoryRepository() {
        seed("3505", "LMBR-2X4-8", 240);
        seed("3505", "PNT-INT-1G", 86);
        seed("3505", "DRL-KIT-20V", 32);
        seed("3505", "PLB-PIPE-10", 120);
        seed("3505", "ELC-WIRE-250", 45);
        seed("3505", "HDW-SCR-100", 400);
        seed("1847", "LMBR-2X4-8", 150);
        seed("1847", "PNT-INT-1G", 60);
        seed("1847", "DRL-KIT-20V", 18);
    }

    private void seed(String storeId, String sku, int onHand) {
        rows.put(key(storeId, sku), new StoreInventory(storeId, sku, onHand, 0));
    }

    private String key(String storeId, String sku) {
        return storeId + "|" + sku;
    }

    public Optional<StoreInventory> find(String storeId, String sku) {
        return Optional.ofNullable(rows.get(key(storeId, sku)));
    }

    public StoreInventory save(StoreInventory row) {
        rows.put(key(row.getStoreId(), row.getSku()), row);
        return row;
    }

    public List<StoreInventory> findByStore(String storeId) {
        List<StoreInventory> out = new ArrayList<>();
        for (StoreInventory row : rows.values()) {
            if (row.getStoreId().equals(storeId)) {
                out.add(row);
            }
        }
        return out;
    }
}
