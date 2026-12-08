package com.dharma.mortgage.service;

public class AdvisorClientNotFoundException extends RuntimeException {
    public AdvisorClientNotFoundException(String id) {
        super("Advisor client not found: " + id);
    }
}
