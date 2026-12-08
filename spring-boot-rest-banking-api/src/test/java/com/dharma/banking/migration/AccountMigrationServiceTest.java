package com.dharma.banking.migration;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.banking.repository.InMemoryAccountRepository;
import java.math.BigDecimal;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Migration and event-consumer tests for the CVS Health Senior Software
 * Development Engineer role (R0970733): legacy-to-cloud ETL with validation
 * and reconciliation, plus Kafka-style event consumption (offsets, schema
 * evolution, dead-letter queue, idempotent redelivery).
 */
class AccountMigrationServiceTest {
    private AccountMigrationService service;
    private InMemoryAccountRepository repository;

    @BeforeEach
    void setUp() {
        repository = new InMemoryAccountRepository();
        service = new AccountMigrationService(repository);
    }

    private static List<String> batch(String... lines) {
        return List.of(lines);
    }

    @Test
    void migratesValidRowsAndReconcilesBalances() {
        MigrationReport report = service.migrate(batch(
                "legacyId,ownerName,accountType,openingBalance",
                "L-001,Ada Lovelace,CHECKING,1000.00",
                "L-002,Grace Hopper,SAVINGS,250.50",
                "",
                "L-003,Alan Turing,checking,49.50"));
        assertEquals(3, report.getTotalRows());
        assertEquals(3, report.getMigrated());
        assertEquals(0, report.getQuarantined());
        assertTrue(report.reconciled());
        assertEquals(0, new BigDecimal("1300.00").compareTo(report.getMigratedBalanceTotal()));
        assertEquals(3, repository.findAll().size());
        assertEquals(3, service.events().size());
    }

    @Test
    void quarantinesBadRowsAndNamesTheField() {
        MigrationReport report = service.migrate(batch(
                "L-001,Ada Lovelace,CHECKING,1000.00",
                "L-002,Grace Hopper,INVESTMENT,250.00",
                "L-003,Alan Turing,SAVINGS,-50.00",
                "L-004,Bad Row,SAVINGS,not-a-number",
                "L-005,Too Few Fields,SAVINGS"));
        assertEquals(5, report.getTotalRows());
        assertEquals(1, report.getMigrated());
        assertEquals(4, report.getQuarantined());
        assertTrue(report.reconciled());
        assertTrue(report.getQuarantinedRows().get(0).getReason().contains("accountType"));
        assertTrue(report.getQuarantinedRows().get(1).getReason().contains("negative"));
        assertTrue(report.getQuarantinedRows().get(2).getReason().contains("not a number"));
        assertTrue(report.getQuarantinedRows().get(3).getReason().contains("4 fields"));
    }

    @Test
    void rejectsMoreThanTwoDecimalPlaces() {
        MigrationReport report = service.migrate(batch("L-001,Ada Lovelace,CHECKING,10.005"));
        assertEquals(0, report.getMigrated());
        assertEquals(1, report.getQuarantined());
        assertTrue(report.getQuarantinedRows().get(0).getReason().contains("2 decimal places"));
    }

    @Test
    void emittedEventsAreVersionedAndKeyedByAccount() {
        service.migrate(batch("L-001,Ada Lovelace,CHECKING,1000.00"));
        MigrationEvent event = service.events().get(0);
        assertEquals(MigrationEvent.CURRENT_SCHEMA_VERSION, event.getSchemaVersion());
        assertEquals("ACCOUNT_MIGRATED", event.getType());
        assertEquals("LEGACY_CORE", event.effectiveSourceSystem());
        assertEquals(event.getAccountId(), event.partitionKey());
        assertEquals("L-001", event.getLegacyId());
    }

    @Test
    void migratedAccountsExistWithTheRightBalances() {
        service.migrate(batch("L-001,Ada Lovelace,SAVINGS,775.25"));
        assertEquals(1, repository.findAll().size());
        assertEquals(0, new BigDecimal("775.25")
                .compareTo(repository.findAll().get(0).getBalance()));
    }

    @Test
    void consumerProcessesEventsAndAdvancesOffsetsPerKey() {
        service.migrate(batch(
                "L-001,Ada Lovelace,CHECKING,100.00",
                "L-002,Grace Hopper,SAVINGS,200.00"));
        MigrationEventConsumer consumer = new MigrationEventConsumer();
        assertEquals(2, consumer.consume(service.events()));
        assertEquals(1, consumer.offsetFor(service.events().get(0).partitionKey()));
        assertEquals(1, consumer.offsetFor(service.events().get(1).partitionKey()));
        assertEquals(0, consumer.deadLetter().size());
    }

    @Test
    void consumerUpgradesV1EventsAndSkipsDuplicates() {
        MigrationEvent v1 = MigrationEvent.v1("L-OLD", "acct-old", new BigDecimal("10.00"));
        MigrationEventConsumer consumer = new MigrationEventConsumer();
        assertEquals(1, consumer.consume(List.of(v1)));
        assertEquals("LEGACY_CORE", consumer.processed().get(0).effectiveSourceSystem());
        assertEquals(0, consumer.consume(List.of(v1)));
        assertEquals(1, consumer.processed().size());
    }

    @Test
    void consumerDeadLettersUnknownSchemaVersions() {
        MigrationEvent good = MigrationEvent.v2("L-001", "acct-1",
                new BigDecimal("10.00"), "LEGACY_CORE");
        // Version 99 comes from a producer newer than this consumer knows.
        // It must be quarantined with the reason named, never guessed at.
        MigrationEvent future = new MigrationEvent(99, "L-002", "acct-2",
                new BigDecimal("20.00"), "LEGACY_CORE");
        MigrationEventConsumer consumer = new MigrationEventConsumer();
        assertEquals(1, consumer.consume(List.of(good, future)));
        assertEquals(1, consumer.deadLetter().size());
        assertTrue(consumer.deadLetter().get(0).getReason().contains("99"));
        assertEquals(1, consumer.processed().size());
    }
}
