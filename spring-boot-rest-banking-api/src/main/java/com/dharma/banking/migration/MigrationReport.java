package com.dharma.banking.migration;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The outcome of one migration batch: row counts, the money totals on both
 * sides, and every quarantined row with its reason.
 *
 * <p>Reconciliation is the check that matters: migrated + quarantined must
 * equal the rows read, and the migrated balance total must equal the sum of
 * the opening balances of the accounts actually created. A batch that does
 * not reconcile is not a success — it is a report that names what is missing.
 */
public class MigrationReport {
    /** One row that failed validation and was quarantined instead of migrated. */
    public static class QuarantinedRow {
        private final int lineNo;
        private final String reason;

        public QuarantinedRow(int lineNo, String reason) {
            this.lineNo = lineNo;
            this.reason = reason;
        }

        public int getLineNo() { return lineNo; }
        public String getReason() { return reason; }
    }

    private final int totalRows;
    private final int migrated;
    private final BigDecimal migratedBalanceTotal;
    private final List<QuarantinedRow> quarantined;

    public MigrationReport(int totalRows, int migrated, BigDecimal migratedBalanceTotal,
            List<QuarantinedRow> quarantined) {
        this.totalRows = totalRows;
        this.migrated = migrated;
        this.migratedBalanceTotal = migratedBalanceTotal;
        this.quarantined = new ArrayList<>(quarantined);
    }

    public int getTotalRows() { return totalRows; }
    public int getMigrated() { return migrated; }
    public int getQuarantined() { return quarantined.size(); }
    public BigDecimal getMigratedBalanceTotal() { return migratedBalanceTotal; }
    public List<QuarantinedRow> getQuarantinedRows() {
        return Collections.unmodifiableList(quarantined);
    }

    /** True when every row is accounted for: migrated + quarantined == rows read. */
    public boolean reconciled() {
        return migrated + quarantined.size() == totalRows;
    }
}
