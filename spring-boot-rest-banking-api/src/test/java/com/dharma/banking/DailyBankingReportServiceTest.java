package com.dharma.banking;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.model.Account;
import com.dharma.banking.reporting.DailyBankingReport;
import com.dharma.banking.reporting.DailyBankingReportService;
import com.dharma.banking.repository.InMemoryAccountRepository;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class DailyBankingReportServiceTest {

    @Test
    void emptyRepositoryReturnsZeroTotals() {
        DailyBankingReport report = new DailyBankingReportService(
                new InMemoryAccountRepository()).dailyReport();

        assertEquals(0, report.accountCount());
        assertEquals(0, report.transactionCount());
        assertEquals(new BigDecimal("0.00"), report.totalBalance());
        assertTrue(report.byAccountType().isEmpty());
    }

    @Test
    void aggregatesBalancesAndTransactionsAcrossAccounts() {
        InMemoryAccountRepository repository = new InMemoryAccountRepository();
        repository.save(new Account("Ada", "CHECKING", new BigDecimal("100.00")));
        repository.save(new Account("Grace", "SAVINGS", new BigDecimal("250.50")));

        DailyBankingReport report = new DailyBankingReportService(repository).dailyReport();

        assertEquals(2, report.accountCount());
        assertEquals(2, report.transactionCount());
        assertEquals(new BigDecimal("350.50"), report.totalBalance());
        assertEquals(new BigDecimal("350.50"), report.totalAvailableBalance());
    }

    @Test
    void heldFundsReduceAvailableButNotLedgerBalance() {
        InMemoryAccountRepository repository = new InMemoryAccountRepository();
        Account account = new Account("Ada", "CHECKING", new BigDecimal("100.00"));
        account.placeHold(new BigDecimal("30.00"));
        repository.save(account);

        DailyBankingReport report = new DailyBankingReportService(repository).dailyReport();

        assertEquals(new BigDecimal("100.00"), report.totalBalance());
        assertEquals(new BigDecimal("30.00"), report.totalHeldAmount());
        assertEquals(new BigDecimal("70.00"), report.totalAvailableBalance());
    }

    @Test
    void groupsAccountsByTypeWithoutOwnerData() {
        InMemoryAccountRepository repository = new InMemoryAccountRepository();
        repository.save(new Account("Ada", "CHECKING", new BigDecimal("100.00")));
        repository.save(new Account("Grace", "CHECKING", new BigDecimal("50.00")));
        repository.save(new Account("Linus", "SAVINGS", new BigDecimal("25.00")));

        DailyBankingReport report = new DailyBankingReportService(repository).dailyReport();

        assertEquals(2, report.byAccountType().get("CHECKING").accountCount());
        assertEquals(new BigDecimal("150.00"),
                report.byAccountType().get("CHECKING").totalBalance());
        assertEquals(1, report.byAccountType().get("SAVINGS").accountCount());
    }
}
