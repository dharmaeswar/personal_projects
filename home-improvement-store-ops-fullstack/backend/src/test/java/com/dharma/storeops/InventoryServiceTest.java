package com.dharma.storeops;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.dharma.storeops.dto.AdjustInventoryRequest;
import com.dharma.storeops.exception.ConflictException;
import com.dharma.storeops.model.StoreInventory;
import com.dharma.storeops.service.InventoryService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

@SpringBootTest
class InventoryServiceTest {

    @Autowired
    private InventoryService inventory;

    private AdjustInventoryRequest adjust(String sku,
                                          AdjustInventoryRequest.AdjustmentType type, int qty) {
        AdjustInventoryRequest req = new AdjustInventoryRequest();
        req.setSku(sku);
        req.setType(type);
        req.setQuantity(qty);
        return req;
    }

    @Test
    void receiveAddsToOnHand() {
        StoreInventory row = inventory.adjust("3505", adjust("ELC-WIRE-250",
                AdjustInventoryRequest.AdjustmentType.RECEIVE, 10));
        assertEquals(55, row.getOnHand());
    }

    @Test
    void writeOffBeyondAvailableIsRejected() {
        assertThrows(ConflictException.class, () -> inventory.adjust("1847",
                adjust("DRL-KIT-20V", AdjustInventoryRequest.AdjustmentType.WRITE_OFF, 999)));
    }

    @Test
    void countBelowReservedIsRejected() {
        // Use a fresh store id so this test never touches seed rows other tests use.
        inventory.adjust("9999", adjust("DRL-KIT-20V",
                AdjustInventoryRequest.AdjustmentType.RECEIVE, 10));
        inventory.reserve("9999", "DRL-KIT-20V", 6);
        assertThrows(ConflictException.class, () -> inventory.adjust("9999",
                adjust("DRL-KIT-20V", AdjustInventoryRequest.AdjustmentType.COUNT, 5)));
        inventory.release("9999", "DRL-KIT-20V", 6);
    }

    @Test
    void unknownSkuAdjustmentFails() {
        assertThrows(Exception.class, () -> inventory.adjust("3505",
                adjust("NOPE-000", AdjustInventoryRequest.AdjustmentType.RECEIVE, 1)));
    }
}
