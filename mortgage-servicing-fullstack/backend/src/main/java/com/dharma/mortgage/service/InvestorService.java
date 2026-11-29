package com.dharma.mortgage.service;

import com.dharma.mortgage.dto.CreateDecisionRequest;
import com.dharma.mortgage.dto.InvestorDecisionResponse;
import com.dharma.mortgage.dto.InvestorPoolResponse;
import com.dharma.mortgage.model.DecisionAction;
import com.dharma.mortgage.model.InvestorDecision;
import com.dharma.mortgage.model.InvestorPool;
import com.dharma.mortgage.model.Loan;
import com.dharma.mortgage.repository.LoanRepository;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Investor marketplace: the serviced loan book sliced into rate-band pools so
 * consultants and investors can judge a pool and record a decision on it.
 * <ul>
 *   <li>Pools are computed from the live loan book on every read, so the view
 *       can never go stale against the loans. Bands: prime &lt; 5.00%,
 *       near-prime 5.00–7.00%, high-yield &gt; 7.00%.</li>
 *   <li>Money is BigDecimal (scale 2); the weighted-average rate is weighted
 *       by remaining principal, never a plain mean of rates.</li>
 *   <li>Decisions are append-only and recorded with their rationale, so a
 *       later reviewer can see why the call was made.</li>
 *   <li>A repeated idempotency key replays the original decision instead of
 *       recording the same call twice.</li>
 * </ul>
 * Logging never includes borrower names, balances, or full loan ids.
 */
@Service
public class InvestorService {
    private static final Logger log = LoggerFactory.getLogger(InvestorService.class);
    private static final BigDecimal PRIME_CUTOFF = new BigDecimal("5.00");
    private static final BigDecimal NEAR_PRIME_CUTOFF = new BigDecimal("7.00");

    private final LoanRepository loanRepository;
    /** idempotencyKey -> recorded decision, kept in memory for this demo. */
    private final Map<String, InvestorDecision> decisionResults = new ConcurrentHashMap<>();
    private final List<InvestorDecision> decisions =
            java.util.Collections.synchronizedList(new ArrayList<>());

    public InvestorService(LoanRepository loanRepository) {
        this.loanRepository = loanRepository;
    }

    /** All three pools, always in the same order, even when the book is empty. */
    public List<InvestorPoolResponse> listPools() {
        List<Loan> loans = loanRepository.findAll();
        LocalDate today = LocalDate.now();
        return List.of(
                poolResponse(InvestorPool.PRIME_ID, "Prime",
                        loans.stream().filter(this::isPrime).toList(), today),
                poolResponse(InvestorPool.NEAR_PRIME_ID, "Near-prime",
                        loans.stream().filter(this::isNearPrime).toList(), today),
                poolResponse(InvestorPool.HIGH_YIELD_ID, "High-yield",
                        loans.stream().filter(this::isHighYield).toList(), today));
    }

    public InvestorPoolResponse getPool(String poolId) {
        return listPools().stream()
                .filter(pool -> pool.getId().equals(poolId))
                .findFirst()
                .orElseThrow(() -> new InvestorPoolNotFoundException(poolId));
    }

    public InvestorDecisionResponse recordDecision(String poolId, CreateDecisionRequest request) {
        getPool(poolId);
        if (request.getAction() == null) {
            throw new IllegalArgumentException("action is required");
        }
        if (request.getRationale() == null || request.getRationale().isBlank()) {
            throw new IllegalArgumentException("rationale is required");
        }
        if (request.getConsultant() == null || request.getConsultant().isBlank()) {
            throw new IllegalArgumentException("consultant is required");
        }
        if (request.getIdempotencyKey() != null
                && decisionResults.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate investor decision replayed from idempotency key");
            return new InvestorDecisionResponse(decisionResults.get(request.getIdempotencyKey()));
        }
        InvestorDecision decision = new InvestorDecision(poolId, request.getAction(),
                request.getRationale(), request.getConsultant(), request.getIdempotencyKey());
        decisions.add(decision);
        if (request.getIdempotencyKey() != null) {
            decisionResults.put(request.getIdempotencyKey(), decision);
        }
        log.info("Investor decision recorded action={}", request.getAction());
        return new InvestorDecisionResponse(decision);
    }

    /** Newest decision first. */
    public List<InvestorDecisionResponse> listDecisions() {
        List<InvestorDecision> copy;
        synchronized (decisions) {
            copy = new ArrayList<>(decisions);
        }
        copy.sort(Comparator.comparing(InvestorDecision::getDecidedAt).reversed()
                .thenComparing(InvestorDecision::getId));
        return copy.stream().map(InvestorDecisionResponse::new).toList();
    }

    private boolean isPrime(Loan loan) {
        return loan.getAnnualRatePct().compareTo(PRIME_CUTOFF) < 0;
    }

    private boolean isNearPrime(Loan loan) {
        return loan.getAnnualRatePct().compareTo(PRIME_CUTOFF) >= 0
                && loan.getAnnualRatePct().compareTo(NEAR_PRIME_CUTOFF) <= 0;
    }

    private boolean isHighYield(Loan loan) {
        return loan.getAnnualRatePct().compareTo(NEAR_PRIME_CUTOFF) > 0;
    }

    private InvestorPoolResponse poolResponse(String id, String name, List<Loan> loans,
                                              LocalDate today) {
        BigDecimal totalPrincipal = loans.stream()
                .map(Loan::getRemainingPrincipal)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        BigDecimal weightedRate = BigDecimal.ZERO;
        if (totalPrincipal.compareTo(BigDecimal.ZERO) > 0) {
            BigDecimal weightedSum = loans.stream()
                    .map(loan -> loan.getAnnualRatePct().multiply(loan.getRemainingPrincipal()))
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            weightedRate = weightedSum.divide(totalPrincipal, 4, RoundingMode.HALF_UP);
        }
        int delinquentCount = (int) loans.stream().filter(loan -> loan.isDelinquent(today)).count();
        BigDecimal delinquencyRate = BigDecimal.ZERO;
        if (!loans.isEmpty()) {
            delinquencyRate = BigDecimal.valueOf(delinquentCount * 100L)
                    .divide(BigDecimal.valueOf(loans.size()), 1, RoundingMode.HALF_UP);
        }
        BigDecimal avgTerm = BigDecimal.ZERO;
        if (!loans.isEmpty()) {
            BigDecimal termSum = loans.stream()
                    .map(loan -> BigDecimal.valueOf(loan.getTermMonths()))
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            avgTerm = termSum.divide(BigDecimal.valueOf(loans.size()), 1, RoundingMode.HALF_UP);
        }
        return new InvestorPoolResponse(new InvestorPool(id, name, loans.size(), totalPrincipal,
                weightedRate, delinquentCount, delinquencyRate, avgTerm));
    }
}
