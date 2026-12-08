package com.dharma.banking.migration;

import com.dharma.banking.dto.CreateAccountRequest;
import com.dharma.banking.model.Account;
import com.dharma.banking.repository.AccountRepository;
import com.dharma.banking.service.AccountService;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Legacy-to-cloud data migration: reads legacy core-banking extract lines,
 * validates and maps each row to a new account, and emits one versioned
 * {@code ACCOUNT_MIGRATED} event per migrated account.
 *
 * <p>Data-quality rules: a bad row never fails the batch — it is quarantined
 * with the failing field named, and the report reconciles migrated +
 * quarantined against rows read. The migrated balance total is checked
 * against the balances of the accounts actually created, so a silent money
 * loss cannot pass as a successful migration. Events are append-only and
 * carry the schema version, so a consumer can read v1 and v2 events and
 * reject versions it does not know.
 */
public class AccountMigrationService {
    private final AccountService accountService;
    private final AccountRepository repository;
    private final List<MigrationEvent> events = new ArrayList<>();

    public AccountMigrationService(AccountRepository repository) {
        this.repository = repository;
        this.accountService = new AccountService(repository);
    }

    /**
     * Migrates one batch of legacy extract lines. Blank lines and the header
     * line ({@code legacyId,...}) are skipped and not counted as rows.
     * Returns a report that reconciles every row read.
     */
    public MigrationReport migrate(List<String> lines) {
        int totalRows = 0;
        int migrated = 0;
        BigDecimal migratedBalanceTotal = BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP);
        List<MigrationReport.QuarantinedRow> quarantined = new ArrayList<>();
        List<Account> created = new ArrayList<>();

        for (int i = 0; i < lines.size(); i++) {
            String line = lines.get(i);
            int lineNo = i + 1;
            if (line.isBlank() || line.trim().toLowerCase().startsWith("legacyid,")) {
                continue;
            }
            totalRows++;
            LegacyAccountRecord record;
            try {
                record = LegacyAccountRecord.parse(line, lineNo);
            } catch (IllegalArgumentException e) {
                quarantined.add(new MigrationReport.QuarantinedRow(lineNo, e.getMessage()));
                continue;
            }
            CreateAccountRequest request = new CreateAccountRequest();
            request.setOwnerName(record.getOwnerName());
            request.setAccountType(record.getAccountType());
            request.setOpeningBalance(record.getOpeningBalance());
            String accountId = accountService.createAccount(request).getId();
            created.add(repository.findById(accountId).orElseThrow());
            migrated++;
            migratedBalanceTotal = migratedBalanceTotal.add(record.getOpeningBalance());
            events.add(MigrationEvent.v2(record.getLegacyId(), accountId,
                    record.getOpeningBalance(), "LEGACY_CORE"));
        }

        // Reconciliation: the money in the created accounts must equal the
        // migrated total — if it does not, the batch is not a success.
        BigDecimal storedTotal = created.stream()
                .map(Account::getBalance)
                .reduce(BigDecimal.ZERO.setScale(2, RoundingMode.HALF_UP), BigDecimal::add);
        if (storedTotal.compareTo(migratedBalanceTotal) != 0) {
            throw new IllegalStateException("migration did not reconcile: migrated total "
                    + migratedBalanceTotal + " but stored total " + storedTotal);
        }
        return new MigrationReport(totalRows, migrated, migratedBalanceTotal, quarantined);
    }

    /** All ACCOUNT_MIGRATED events emitted so far, in write order. */
    public List<MigrationEvent> events() {
        return Collections.unmodifiableList(new ArrayList<>(events));
    }
}
