package com.dharma.banking.dto;

import com.dharma.banking.pharmacy.DispensingOrder;
import jakarta.validation.constraints.NotNull;

public class AdvanceOrderRequest {
    @NotNull(message = "toStatus is required")
    private DispensingOrder.Status toStatus;

    public DispensingOrder.Status getToStatus() { return toStatus; }
    public void setToStatus(DispensingOrder.Status toStatus) { this.toStatus = toStatus; }
}
