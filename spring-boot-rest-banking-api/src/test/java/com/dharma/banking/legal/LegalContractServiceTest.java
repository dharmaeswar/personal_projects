package com.dharma.banking.legal;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import org.junit.jupiter.api.Test;

class LegalContractServiceTest {
    private CreateLegalContractRequest request(String key, boolean complete) {
        CreateLegalContractRequest request = new CreateLegalContractRequest();
        request.setMatterReference("MATTER-001");
        request.setTitle("Synthetic services agreement");
        request.setIdempotencyKey(key);
        List<CreateLegalContractRequest.ClauseRequest> clauses = new java.util.ArrayList<>();
        clauses.add(clause("Confidentiality", "Each party protects confidential information and data."));
        clauses.add(clause("Termination", "Either party may terminate for convenience with notice."));
        if (complete) {
            clauses.add(clause("Governing Law", "This agreement is governed by applicable law."));
            clauses.add(clause("Limitation of Liability", "Liability is capped at fees paid."));
        }
        request.setClauses(clauses);
        return request;
    }

    private CreateLegalContractRequest.ClauseRequest clause(String heading, String text) {
        CreateLegalContractRequest.ClauseRequest clause =
                new CreateLegalContractRequest.ClauseRequest();
        clause.setHeading(heading);
        clause.setText(text);
        return clause;
    }

    @Test
    void createStartsDraftWithAuditEvent() {
        LegalContractService service = new LegalContractService();
        LegalContractResponse created = service.createContract(request("k1", true));
        assertEquals(LegalContract.Status.DRAFT, created.getStatus());
        assertEquals(4, created.getClauseHeadings().size());
        assertEquals(1, service.eventsFor(created.getId()).size());
        assertEquals("CONTRACT_CREATED", service.eventsFor(created.getId()).get(0).type());
    }

    @Test
    void idempotencyKeyReplaysOriginalContract() {
        LegalContractService service = new LegalContractService();
        LegalContractResponse first = service.createContract(request("dup", true));
        LegalContractResponse replay = service.createContract(request("dup", true));
        assertEquals(first.getId(), replay.getId());
        assertEquals(1, service.listContracts(null).size());
    }

    @Test
    void legalLifecycleAdvancesAndRecordsEvents() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k2", true)).getId();
        assertEquals(LegalContract.Status.IN_REVIEW,
                service.advanceContract(id, LegalContract.Status.IN_REVIEW).getStatus());
        assertEquals(LegalContract.Status.APPROVED,
                service.advanceContract(id, LegalContract.Status.APPROVED).getStatus());
        assertEquals(LegalContract.Status.EXECUTED,
                service.advanceContract(id, LegalContract.Status.EXECUTED).getStatus());
        assertEquals(LegalContract.Status.TERMINATED,
                service.advanceContract(id, LegalContract.Status.TERMINATED).getStatus());
        assertEquals(5, service.eventsFor(id).size());
    }

    @Test
    void illegalTransitionIsRejected() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k3", true)).getId();
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceContract(id, LegalContract.Status.EXECUTED));
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceContract(id, LegalContract.Status.TERMINATED));
    }

    @Test
    void terminatedIsTerminal() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k4", true)).getId();
        service.advanceContract(id, LegalContract.Status.IN_REVIEW);
        service.advanceContract(id, LegalContract.Status.APPROVED);
        service.advanceContract(id, LegalContract.Status.TERMINATED);
        assertThrows(IllegalArgumentException.class,
                () -> service.advanceContract(id, LegalContract.Status.IN_REVIEW));
    }

    @Test
    void searchRanksHeadingMatchesAboveTextMatches() {
        LegalContractService service = new LegalContractService();
        service.createContract(request("k5", true));
        List<LegalContractService.ClauseHit> hits = service.searchClauses("termination", 10);
        assertFalse(hits.isEmpty());
        assertEquals("Termination", hits.get(0).heading());
        assertTrue(hits.get(0).matchedTerms().contains("termination"));
        assertTrue(hits.get(0).score() >= 2);
    }

    @Test
    void searchFindsTextTermsAndRespectsLimit() {
        LegalContractService service = new LegalContractService();
        service.createContract(request("k6", true));
        List<LegalContractService.ClauseHit> hits =
                service.searchClauses("confidential information data", 1);
        assertEquals(1, hits.size());
        assertEquals("Confidentiality", hits.get(0).heading());
    }

    @Test
    void searchWithOnlyStopwordsIsRejected() {
        LegalContractService service = new LegalContractService();
        service.createContract(request("k7", true));
        assertThrows(IllegalArgumentException.class, () -> service.searchClauses("the and of", 10));
    }

    @Test
    void anomalyReportFlagsMissingClauseFamilies() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k8", false)).getId();
        LegalContractService.AnomalyReport report = service.anomaliesFor(id);
        assertFalse(report.complete());
        assertEquals(List.of("governing law", "liability"), report.missingClauseFamilies());
    }

    @Test
    void completeContractHasNoAnomalies() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k9", true)).getId();
        LegalContractService.AnomalyReport report = service.anomaliesFor(id);
        assertTrue(report.complete());
        assertTrue(report.missingClauseFamilies().isEmpty());
    }

    @Test
    void unknownContractThrowsNotFound() {
        LegalContractService service = new LegalContractService();
        assertThrows(LegalContractNotFoundException.class, () -> service.getContract("missing"));
        assertThrows(LegalContractNotFoundException.class, () -> service.anomaliesFor("missing"));
    }

    @Test
    void listFiltersByStatus() {
        LegalContractService service = new LegalContractService();
        String id = service.createContract(request("k10", true)).getId();
        service.createContract(request("k11", true));
        service.advanceContract(id, LegalContract.Status.IN_REVIEW);
        assertEquals(1, service.listContracts("IN_REVIEW").size());
        assertEquals(1, service.listContracts("DRAFT").size());
        assertEquals(2, service.listContracts(null).size());
    }
}
