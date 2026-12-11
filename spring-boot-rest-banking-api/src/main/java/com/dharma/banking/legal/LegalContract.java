package com.dharma.banking.legal;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * A synthetic legal contract in a Corporate IT Legal Technology platform:
 * contract lifecycle management plus contract intelligence/search.
 * All data is synthetic demo data. Contracts carry only a de-identified
 * matter reference, never a real counterparty name, and nothing here
 * describes a real Visa system or a real legal document.
 *
 * Lifecycle: DRAFT -> IN_REVIEW -> APPROVED -> EXECUTED. A contract may be
 * TERMINATED from APPROVED or EXECUTED only; TERMINATED is terminal.
 */
public class LegalContract {
    public enum Status {
        DRAFT, IN_REVIEW, APPROVED, EXECUTED, TERMINATED
    }

    /** One clause of a contract: a heading plus its synthetic text. */
    public record Clause(String heading, String text) {
    }

    /** Append-only audit event for one contract state change. */
    public record Event(String type, String contractId, String summary, Instant at) {
        public Event(String type, String contractId, String summary) {
            this(type, contractId, summary, Instant.now());
        }
    }

    private final String id;
    private final String matterReference;
    private final String title;
    private final List<Clause> clauses;
    private Status status;
    private final Instant createdAt;
    private Instant updatedAt;

    public LegalContract(String matterReference, String title, List<Clause> clauses) {
        this.id = UUID.randomUUID().toString();
        this.matterReference = matterReference;
        this.title = title;
        this.clauses = List.copyOf(clauses);
        this.status = Status.DRAFT;
        this.createdAt = Instant.now();
        this.updatedAt = createdAt;
    }

    public String getId() { return id; }
    public String getMatterReference() { return matterReference; }
    public String getTitle() { return title; }
    public List<Clause> getClauses() { return clauses; }
    public synchronized Status getStatus() { return status; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getUpdatedAt() { return updatedAt; }

    /** Moves the contract to the next lifecycle state. Caller enforces legality. */
    public synchronized void advanceTo(Status next) {
        this.status = next;
        this.updatedAt = Instant.now();
    }
}
