package com.dharma.banking.digitalassets;

import java.util.List;

/**
 * Result of reconciling the local transfer ledger against one provider
 * statement. Four break types, mirroring the payment-message reconciliation
 * in this service: a movement the provider never saw, a provider row with no
 * local movement, a duplicated correlation id, and an amount that disagrees.
 * Every break names its correlation id so the exception queue can work it.
 */
public class ReconciliationReport {
    private final int matched;
    private final List<String> missingInProvider;
    private final List<String> missingLocally;
    private final List<String> amountMismatches;
    private final List<String> duplicateCorrelationIds;

    public ReconciliationReport(int matched, List<String> missingInProvider,
            List<String> missingLocally, List<String> amountMismatches,
            List<String> duplicateCorrelationIds) {
        this.matched = matched;
        this.missingInProvider = List.copyOf(missingInProvider);
        this.missingLocally = List.copyOf(missingLocally);
        this.amountMismatches = List.copyOf(amountMismatches);
        this.duplicateCorrelationIds = List.copyOf(duplicateCorrelationIds);
    }

    public int getMatched() { return matched; }
    public List<String> getMissingInProvider() { return missingInProvider; }
    public List<String> getMissingLocally() { return missingLocally; }
    public List<String> getAmountMismatches() { return amountMismatches; }
    public List<String> getDuplicateCorrelationIds() { return duplicateCorrelationIds; }

    /** True when every local movement matched exactly one provider row. */
    public boolean isClean() {
        return missingInProvider.isEmpty() && missingLocally.isEmpty()
                && amountMismatches.isEmpty() && duplicateCorrelationIds.isEmpty();
    }
}
