package com.dharma.mortgage;

import com.dharma.mortgage.dto.CreateDecisionRequest;
import com.dharma.mortgage.model.DecisionAction;
import com.dharma.mortgage.model.Loan;
import com.dharma.mortgage.repository.InMemoryLoanRepository;
import com.dharma.mortgage.service.InvestorPoolNotFoundException;
import com.dharma.mortgage.service.InvestorService;
import java.math.BigDecimal;
import java.time.LocalDate;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class InvestorServiceTest {
    private InMemoryLoanRepository repository;
    private InvestorService service;

    @BeforeEach
    void setUp() {
        repository = new InMemoryLoanRepository();
        service = new InvestorService(repository);
    }

    private Loan seedLoan(String borrower, String principal, String rate, int termMonths,
                          LocalDate startDate) {
        Loan loan = new Loan(borrower, new BigDecimal(principal), new BigDecimal(rate),
                termMonths, startDate, new BigDecimal("250.00"));
        repository.save(loan);
        return loan;
    }

    private CreateDecisionRequest decisionRequest(DecisionAction action, String rationale,
                                                  String consultant, String key) {
        CreateDecisionRequest request = new CreateDecisionRequest();
        request.setAction(action);
        request.setRationale(rationale);
        request.setConsultant(consultant);
        request.setIdempotencyKey(key);
        return request;
    }

    @Test
    void poolsGroupLoansByRateBand() {
        seedLoan("Prime Borrower", "200000", "4.50", 360, LocalDate.now());
        seedLoan("Near-Prime Borrower", "150000", "6.00", 360, LocalDate.now());
        seedLoan("High-Yield Borrower", "100000", "8.25", 360, LocalDate.now());
        var pools = service.listPools();
        assertEquals(3, pools.size());
        assertEquals("prime", pools.get(0).getId());
        assertEquals(1, pools.get(0).getLoanCount());
        assertEquals(0, new BigDecimal("200000.00").compareTo(pools.get(0).getTotalPrincipal()));
        assertEquals(1, pools.get(1).getLoanCount());
        assertEquals(1, pools.get(2).getLoanCount());
        assertEquals("near-prime", pools.get(1).getId());
        assertEquals("high-yield", pools.get(2).getId());
    }

    @Test
    void bandBoundariesAreInclusiveAtFiveAndSeven() {
        seedLoan("At Five", "100000", "5.00", 360, LocalDate.now());
        seedLoan("At Seven", "100000", "7.00", 360, LocalDate.now());
        seedLoan("Just Above Seven", "100000", "7.01", 360, LocalDate.now());
        var pools = service.listPools();
        assertEquals(0, pools.get(0).getLoanCount());
        assertEquals(2, pools.get(1).getLoanCount());
        assertEquals(1, pools.get(2).getLoanCount());
    }

    @Test
    void weightedAverageRateUsesRemainingPrincipal() {
        seedLoan("Small Low Rate", "100000", "4.00", 360, LocalDate.now());
        seedLoan("Large Higher Rate", "300000", "4.80", 360, LocalDate.now());
        var prime = service.listPools().get(0);
        // (4.00 x 100000 + 4.80 x 300000) / 400000 = 4.6000, not the plain mean 4.40.
        assertEquals(0, new BigDecimal("4.6000").compareTo(prime.getWeightedAvgRatePct()));
    }

    @Test
    void delinquencyRateCountsStaleLoans() {
        seedLoan("Current Borrower", "200000", "4.50", 360, LocalDate.now());
        seedLoan("Stale Borrower", "200000", "4.50", 360, LocalDate.now().minusDays(60));
        var prime = service.listPools().get(0);
        assertEquals(2, prime.getLoanCount());
        assertEquals(1, prime.getDelinquentCount());
        assertEquals(0, new BigDecimal("50.0").compareTo(prime.getDelinquencyRatePct()));
    }

    @Test
    void emptyBookYieldsThreeZeroPools() {
        var pools = service.listPools();
        assertEquals(3, pools.size());
        for (var pool : pools) {
            assertEquals(0, pool.getLoanCount());
            assertEquals(0, BigDecimal.ZERO.compareTo(pool.getTotalPrincipal()));
            assertEquals(0, BigDecimal.ZERO.compareTo(pool.getWeightedAvgRatePct()));
        }
    }

    @Test
    void decisionRecordedAndListed() {
        seedLoan("Prime Borrower", "200000", "4.50", 360, LocalDate.now());
        var decision = service.recordDecision("prime",
                decisionRequest(DecisionAction.HOLD, "Stable performance, hold.",
                        "A. Consultant", null));
        assertEquals("prime", decision.getPoolId());
        assertEquals(DecisionAction.HOLD, decision.getAction());
        assertEquals("Stable performance, hold.", decision.getRationale());
        assertEquals(1, service.listDecisions().size());
        assertEquals(decision.getId(), service.listDecisions().get(0).getId());
    }

    @Test
    void replayedIdempotencyKeyDoesNotDuplicateDecision() {
        seedLoan("Prime Borrower", "200000", "4.50", 360, LocalDate.now());
        service.recordDecision("prime",
                decisionRequest(DecisionAction.WATCH, "Watching rate drift.",
                        "A. Consultant", "dec-1"));
        var replay = service.recordDecision("prime",
                decisionRequest(DecisionAction.WATCH, "Watching rate drift.",
                        "A. Consultant", "dec-1"));
        assertEquals(1, service.listDecisions().size());
        assertEquals(service.listDecisions().get(0).getId(), replay.getId());
    }

    @Test
    void unknownPoolThrows() {
        assertThrows(InvestorPoolNotFoundException.class,
                () -> service.recordDecision("no-such-pool",
                        decisionRequest(DecisionAction.HOLD, "Hold.", "A. Consultant", null)));
        assertThrows(InvestorPoolNotFoundException.class, () -> service.getPool("no-such-pool"));
    }

    @Test
    void blankRationaleOrConsultantRejected() {
        seedLoan("Prime Borrower", "200000", "4.50", 360, LocalDate.now());
        assertThrows(IllegalArgumentException.class, () -> service.recordDecision("prime",
                decisionRequest(DecisionAction.HOLD, "  ", "A. Consultant", null)));
        assertThrows(IllegalArgumentException.class, () -> service.recordDecision("prime",
                decisionRequest(DecisionAction.HOLD, "Hold.", "", null)));
        assertEquals(0, service.listDecisions().size());
    }
}
