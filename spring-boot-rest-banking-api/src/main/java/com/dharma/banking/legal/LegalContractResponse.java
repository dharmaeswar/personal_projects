package com.dharma.banking.legal;

import java.time.Instant;
import java.util.List;

public class LegalContractResponse {
    private final String id;
    private final String matterReference;
    private final String title;
    private final LegalContract.Status status;
    private final List<String> clauseHeadings;
    private final Instant createdAt;
    private final Instant updatedAt;

    public LegalContractResponse(LegalContract contract) {
        this.id = contract.getId();
        this.matterReference = contract.getMatterReference();
        this.title = contract.getTitle();
        this.status = contract.getStatus();
        this.clauseHeadings = contract.getClauses().stream()
                .map(LegalContract.Clause::heading)
                .toList();
        this.createdAt = contract.getCreatedAt();
        this.updatedAt = contract.getUpdatedAt();
    }

    public String getId() { return id; }
    public String getMatterReference() { return matterReference; }
    public String getTitle() { return title; }
    public LegalContract.Status getStatus() { return status; }
    public List<String> getClauseHeadings() { return clauseHeadings; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }
}
