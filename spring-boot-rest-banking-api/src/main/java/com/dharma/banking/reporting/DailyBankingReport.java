package com.dharma.banking.reporting;

import java.math.BigDecimal;
import java.util.Map;

/** Aggregate, de-identified banking report for business and regulatory review. */
public record DailyBankingReport(
        int accountCount,
        int transactionCount,
        BigDecimal totalBalance,
        BigDecimal totalHeldAmount,
        BigDecimal totalAvailableBalance,
        Map<String, AccountTypeSummary> byAccountType) {

    public record AccountTypeSummary(
            int accountCount,
            BigDecimal totalBalance,
            BigDecimal totalAvailableBalance) {
    }
}
