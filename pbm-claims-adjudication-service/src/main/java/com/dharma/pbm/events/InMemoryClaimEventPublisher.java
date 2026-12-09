package com.dharma.pbm.events;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import org.springframework.stereotype.Component;

@Component
public class InMemoryClaimEventPublisher implements ClaimEventPublisher {

    private final List<ClaimEvent> events = new CopyOnWriteArrayList<>();

    @Override
    public void publishReceived(String claimId) {
        events.add(new ClaimEvent(RECEIVED_TOPIC, claimId, "CLAIM_RECEIVED", "RECEIVED"));
    }

    @Override
    public void publishAdjudicated(String claimId, String status) {
        events.add(new ClaimEvent(ADJUDICATED_TOPIC, claimId, "CLAIM_ADJUDICATED", status));
    }

    public List<ClaimEvent> events() {
        return new ArrayList<>(events);
    }

    public List<ClaimEvent> eventsFor(String claimId) {
        return events.stream().filter(e -> e.getClaimId().equals(claimId)).toList();
    }
}
