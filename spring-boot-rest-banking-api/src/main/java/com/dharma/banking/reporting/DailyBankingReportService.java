package com.dharma.banking.reporting;

import com.dharma.banking.model.Account;
import com.dharma.banking.repository.AccountRepository;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.springframework.stereotype.Service;

/**
 * Builds a daily aggregate report across banking accounts. The report contains
 * totals only: no owner names, account ids, or transaction memos leave the service.
 */
@Service
public class DailyBankingReportService {
    private final AccountRepository repository;

    public DailyBankingReportService(AccountRepository repository) {
        this.repository = repository;
    }

    public DailyBankingReport dailyReport() {
        List<Account> accounts = repository.findAll();
        BigDecimal totalBalance = money(BigDecimal.ZERO);
        BigDecimal totalHeld = money(BigDecimal.ZERO);
        BigDecimal totalAvailable = money(BigDecimal.ZERO);
        int transactionCount = 0;
        Map<String, MutableSummary> grouped = new TreeMap<>();

        for (Account account : accounts) {
            BigDecimal balance = account.getBalance();
            BigDecimal held = account.getHeldAmount();
            BigDecimal available = account.getAvailableBalance();
            totalBalance = totalBalance.add(balance);
            totalHeld = totalHeld.add(held);
            totalAvailable = totalAvailable.add(available);
            transactionCount += account.getTransactions().size();

            MutableSummary summary = grouped.computeIfAbsent(
                    account.getAccountType(), ignored -> new MutableSummary());
            summary.accountCount++;
            summary.totalBalance = summary.totalBalance.add(balance);
            summary.totalAvailableBalance = summary.totalAvailableBalance.add(available);
        }

        Map<String, DailyBankingReport.AccountTypeSummary> byType = new TreeMap<>();
        grouped.forEach((type, summary) -> byType.put(type,
                new DailyBankingReport.AccountTypeSummary(
                        summary.accountCount,
                        money(summary.totalBalance),
                        money(summary.totalAvailableBalance))));

        return new DailyBankingReport(
                accounts.size(),
                transactionCount,
                money(totalBalance),
                money(totalHeld),
                money(totalAvailable),
                Map.copyOf(byType));
    }

    private static BigDecimal money(BigDecimal value) {
        return value.setScale(2, RoundingMode.HALF_UP);
    }

    private static final class MutableSummary {
        private int accountCount;
        private BigDecimal totalBalance = BigDecimal.ZERO;
        private BigDecimal totalAvailableBalance = BigDecimal.ZERO;
    }
}
