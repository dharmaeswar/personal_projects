package com.dharma.mortgage.service;

public class SupportTicketNotFoundException extends RuntimeException {
    public SupportTicketNotFoundException(String id) {
        super("Support ticket not found: " + id);
    }
}
