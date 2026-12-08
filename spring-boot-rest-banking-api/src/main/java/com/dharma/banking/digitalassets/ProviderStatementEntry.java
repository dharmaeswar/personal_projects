package com.dharma.banking.digitalassets;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;

/**
 * One row of a custody provider's statement, as received over the provider
 * integration (file/batch or API): the provider's view of one movement,
 * keyed by the same correlation id the bank application uses. Reconciliation
 * compares these rows against the local transfer ledger.
 */
public class ProviderStatementEntry {
    private String correlationId;
    private BigDecimal amount;
    private String status;

    public String getCorrelationId() { return correlationId; }
    public void setCorrelationId(String correlationId) { this.correlationId = correlationId; }
    public BigDecimal getAmount() { return amount; }
    public void setAmount(BigDecimal amount) { this.amount = amount; }
    public String getStatus() { return status; }
    public void setStatus(String status) { this.status = status; }
}
