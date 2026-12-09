package com.dharma.pbm.events;

/**
 * Publishes claim events. The topics and payload shape are the Kafka contract:
 * {@code pbm.claims.received} and {@code pbm.claims.adjudicated}, keyed by claim id.
 * The in-memory implementation records events for tests and local runs; swapping
 * in a spring-kafka producer means implementing this one interface — the service
 * code does not change. No broker is required to run or test this service.
 */
public interface ClaimEventPublisher {

    String RECEIVED_TOPIC = "pbm.claims.received";
    String ADJUDICATED_TOPIC = "pbm.claims.adjudicated";

    void publishReceived(String claimId);

    void publishAdjudicated(String claimId, String status);
}
