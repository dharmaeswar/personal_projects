package com.dharma.storeops.controller;

import com.dharma.storeops.dto.AdjustInventoryRequest;
import com.dharma.storeops.model.StoreInventory;
import com.dharma.storeops.service.InventoryService;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/stores/{storeId}/inventory")
public class InventoryController {
    private final InventoryService inventory;

    public InventoryController(InventoryService inventory) {
        this.inventory = inventory;
    }

    @GetMapping
    public List<StoreInventory> list(@PathVariable String storeId) {
        return inventory.listForStore(storeId);
    }

    @GetMapping("/{sku}")
    public StoreInventory get(@PathVariable String storeId, @PathVariable String sku) {
        return inventory.get(storeId, sku);
    }

    @PostMapping("/adjust")
    public StoreInventory adjust(@PathVariable String storeId,
                                 @Valid @RequestBody AdjustInventoryRequest request) {
        return inventory.adjust(storeId, request);
    }
}
