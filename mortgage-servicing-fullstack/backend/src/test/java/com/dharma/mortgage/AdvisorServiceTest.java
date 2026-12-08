package com.dharma.mortgage;

import com.dharma.mortgage.dto.CreateAdvisorClientRequest;
import com.dharma.mortgage.dto.RecordReviewRequest;
import com.dharma.mortgage.model.RiskProfile;
import com.dharma.mortgage.service.AdvisorClientNotFoundException;
import com.dharma.mortgage.service.AdvisorService;
import java.math.BigDecimal;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class AdvisorServiceTest {
    private final AdvisorService service = new AdvisorService();

    private String createClient(String advisorId, String email, String risk,
            String assets, int accounts) {
        CreateAdvisorClientRequest request = new CreateAdvisorClientRequest();
        request.setAdvisorId(advisorId);
        request.setClientName("Demo Client");
        request.setEmail(email);
        request.setRiskProfile(RiskProfile.valueOf(risk));
        request.setTotalAssets(new BigDecimal(assets));
        request.setAccountCount(accounts);
        return service.createClient(request).getId();
    }

    private RecordReviewRequest reviewRequest(LocalDate date) {
        RecordReviewRequest request = new RecordReviewRequest();
        request.setReviewDate(date);
        return request;
    }

    @Test
    void newClientStartsWithReviewDue() {
        var client = service.getClient(
                createClient("ADV-1001", "client@example.com", "MODERATE", "250000.00", 3));
        assertEquals("ADV-1001", client.getAdvisorId());
        assertEquals(new BigDecimal("250000.00"), client.getTotalAssets());
        assertTrue(client.isReviewDue());
    }

    @Test
    void recordingAReviewClearsTheDueFlag() {
        String id = createClient("ADV-1001", "client@example.com", "CONSERVATIVE",
                "100000.00", 2);
        var reviewed = service.recordReview(id, reviewRequest(LocalDate.now()));
        assertEquals(LocalDate.now(), reviewed.getLastReviewDate());
        assertFalse(reviewed.isReviewDue());
    }

    @Test
    void aReviewOlderThanAYearIsDueAgain() {
        String id = createClient("ADV-1001", "client@example.com", "AGGRESSIVE",
                "50000.00", 1);
        var reviewed = service.recordReview(id,
                reviewRequest(LocalDate.now().minusDays(400)));
        assertTrue(reviewed.isReviewDue());
    }

    @Test
    void futureReviewDateIsRejected() {
        String id = createClient("ADV-1001", "client@example.com", "MODERATE",
                "10000.00", 1);
        assertThrows(IllegalArgumentException.class, () ->
                service.recordReview(id, reviewRequest(LocalDate.now().plusDays(1))));
    }

    @Test
    void unknownClientThrowsNotFound() {
        assertThrows(AdvisorClientNotFoundException.class,
                () -> service.getClient("no-such-id"));
    }

    @Test
    void bookSummaryCountsOnlyTheAdvisorAskedFor() {
        createClient("ADV-1001", "a@example.com", "MODERATE", "100000.00", 2);
        createClient("ADV-1001", "b@example.com", "CONSERVATIVE", "50000.00", 1);
        createClient("ADV-2002", "c@example.com", "AGGRESSIVE", "999999.00", 4);
        var summary = service.bookSummary("ADV-1001");
        assertEquals(2, summary.getTotalClients());
        assertEquals(new BigDecimal("150000.00"), summary.getTotalAssets());
        assertEquals(1, summary.getClientsByRiskProfile().get(RiskProfile.MODERATE));
        assertEquals(1, summary.getClientsByRiskProfile().get(RiskProfile.CONSERVATIVE));
        assertEquals(0, summary.getClientsByRiskProfile().get(RiskProfile.AGGRESSIVE));
        assertEquals(2, summary.getClientsNeedingReview());
    }

    @Test
    void listClientsFiltersByAdvisor() {
        createClient("ADV-1001", "a@example.com", "MODERATE", "1000.00", 1);
        createClient("ADV-2002", "b@example.com", "MODERATE", "2000.00", 1);
        assertEquals(1, service.listClients("ADV-1001").size());
        assertEquals(2, service.listClients(null).size());
    }
}
