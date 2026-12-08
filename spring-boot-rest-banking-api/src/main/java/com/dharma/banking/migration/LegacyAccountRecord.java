package com.dharma.banking.migration;

import java.math.BigDecimal;

/**
 * One row of a legacy core-banking extract, as a flat CSV line:
 * {@code legacyId,ownerName,accountType,openingBalance}.
 *
 * <p>Parsing validates every field and names the failing one, so a bad row can
 * be quarantined with a reason instead of failing the whole migration batch.
 * Money is BigDecimal, scale 2 — never double. Account types are the two the
 * service supports: CHECKING and SAVINGS.
 */
public class LegacyAccountRecord {
    private final String legacyId;
    private final String ownerName;
    private final String accountType;
    private final BigDecimal openingBalance;

    public LegacyAccountRecord(String legacyId, String ownerName, String accountType,
            BigDecimal openingBalance) {
        this.legacyId = legacyId;
        this.ownerName = ownerName;
        this.accountType = accountType;
        this.openingBalance = openingBalance;
    }

    /** Parses one legacy line. Throws IllegalArgumentException naming the bad field. */
    public static LegacyAccountRecord parse(String line, int lineNo) {
        String[] fields = line.split(",", -1);
        if (fields.length != 4) {
            throw new IllegalArgumentException("line " + lineNo + ": expected 4 fields, found "
                    + fields.length);
        }
        String legacyId = fields[0].trim();
        String ownerName = fields[1].trim();
        String accountType = fields[2].trim().toUpperCase();
        String balanceText = fields[3].trim();
        if (legacyId.isEmpty()) {
            throw new IllegalArgumentException("line " + lineNo + ": legacyId is blank");
        }
        if (ownerName.isEmpty()) {
            throw new IllegalArgumentException("line " + lineNo + ": ownerName is blank");
        }
        if (!accountType.equals("CHECKING") && !accountType.equals("SAVINGS")) {
            throw new IllegalArgumentException("line " + lineNo + ": accountType '" + fields[2].trim()
                    + "' is not CHECKING or SAVINGS");
        }
        BigDecimal balance;
        try {
            balance = new BigDecimal(balanceText);
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("line " + lineNo + ": openingBalance '" + balanceText
                    + "' is not a number");
        }
        if (balance.scale() > 2) {
            throw new IllegalArgumentException("line " + lineNo + ": openingBalance '" + balanceText
                    + "' has more than 2 decimal places");
        }
        if (balance.compareTo(BigDecimal.ZERO) < 0) {
            throw new IllegalArgumentException("line " + lineNo + ": openingBalance '" + balanceText
                    + "' is negative");
        }
        return new LegacyAccountRecord(legacyId, ownerName, accountType,
                balance.setScale(2, java.math.RoundingMode.HALF_UP));
    }

    public String getLegacyId() { return legacyId; }
    public String getOwnerName() { return ownerName; }
    public String getAccountType() { return accountType; }
    public BigDecimal getOpeningBalance() { return openingBalance; }
}
