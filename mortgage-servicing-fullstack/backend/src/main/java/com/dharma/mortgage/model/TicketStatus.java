package com.dharma.mortgage.model;

/** Lifecycle: OPEN -> IN_PROGRESS -> RESOLVED, or OPEN/IN_PROGRESS -> CANCELLED. */
public enum TicketStatus { OPEN, IN_PROGRESS, RESOLVED, CANCELLED }
