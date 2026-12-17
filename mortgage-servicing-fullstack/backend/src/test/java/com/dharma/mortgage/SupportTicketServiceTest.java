package com.dharma.mortgage;

import com.dharma.mortgage.dto.CreateSupportTicketRequest;
import com.dharma.mortgage.dto.SupportTicketResponse;
import com.dharma.mortgage.model.TicketCategory;
import com.dharma.mortgage.model.TicketPriority;
import com.dharma.mortgage.model.TicketStatus;
import com.dharma.mortgage.service.InvalidTicketStateException;
import com.dharma.mortgage.service.SupportTicketService;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class SupportTicketServiceTest {
    private final SupportTicketService service = new SupportTicketService();

    private SupportTicketResponse create(String message) {
        CreateSupportTicketRequest request = new CreateSupportTicketRequest();
        request.setMemberRef("MBR-DEMO-1");
        request.setMessage(message);
        return service.create(request);
    }

    @Test
    void classifiesBillingWithConfidenceAndMatchedTerms() {
        SupportTicketResponse ticket = create("My billing invoice shows a wrong charge");
        assertEquals(TicketCategory.BILLING, ticket.getCategory());
        assertTrue(ticket.getConfidence() > 0.55);
        assertTrue(ticket.getMatchedTerms().contains("billing"));
        assertEquals(TicketStatus.OPEN, ticket.getStatus());
    }

    @Test
    void lockedLoginIsHighPriorityAccountAccess() {
        SupportTicketResponse ticket = create("I am locked out and my login password fails");
        assertEquals(TicketCategory.ACCOUNT_ACCESS, ticket.getCategory());
        assertEquals(TicketPriority.HIGH, ticket.getPriority());
    }

    @Test
    void redactsSensitivePatternsBeforeStorage() {
        SupportTicketResponse ticket = create(
                "Urgent billing help, ssn 123-45-6789, email a@b.com, phone 716-555-0100");
        assertEquals(TicketPriority.URGENT, ticket.getPriority());
        assertFalse(ticket.getMessage().contains("123-45-6789"));
        assertFalse(ticket.getMessage().contains("a@b.com"));
        assertFalse(ticket.getMessage().contains("716-555-0100"));
        assertTrue(ticket.getMessage().contains("[REDACTED-SSN]"));
    }

    @Test
    void unknownTextFallsBackToOtherWithLowConfidence() {
        SupportTicketResponse ticket = create("Hello there, just checking in");
        assertEquals(TicketCategory.OTHER, ticket.getCategory());
        assertEquals(0.25, ticket.getConfidence());
    }

    @Test
    void lifecycleIsGuardedAndSummaryCounts() {
        SupportTicketResponse ticket = create("The website upload shows an error");
        assertThrows(InvalidTicketStateException.class,
                () -> service.transition(ticket.getId(), "resolve"));
        service.transition(ticket.getId(), "start");
        SupportTicketResponse resolved = service.transition(ticket.getId(), "resolve");
        assertEquals(TicketStatus.RESOLVED, resolved.getStatus());
        assertThrows(InvalidTicketStateException.class,
                () -> service.transition(ticket.getId(), "cancel"));
        assertEquals(1, service.summary().getTotalTickets());
        assertEquals(1, service.summary().getCountsByCategory().get(TicketCategory.TECHNICAL));
    }
}
