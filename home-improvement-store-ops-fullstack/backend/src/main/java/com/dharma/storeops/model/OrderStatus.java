package com.dharma.storeops.model;

public enum OrderStatus {
    PLACED,
    READY_FOR_PICKUP,
    PICKED_UP,
    CANCELLED;

    /** Legal next states from this state; anything else is a 409. */
    public boolean canMoveTo(OrderStatus next) {
        return switch (this) {
            case PLACED -> next == READY_FOR_PICKUP || next == CANCELLED;
            case READY_FOR_PICKUP -> next == PICKED_UP || next == CANCELLED;
            case PICKED_UP, CANCELLED -> false;
        };
    }
}
