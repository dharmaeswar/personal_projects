package com.dharma.banking.legal;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import java.util.List;

public class CreateLegalContractRequest {
    @NotBlank(message = "matterReference is required")
    private String matterReference;

    @NotBlank(message = "title is required")
    private String title;

    @NotEmpty(message = "at least one clause is required")
    @Valid
    private List<ClauseRequest> clauses;

    /** Client-supplied idempotency key: replaying the same key returns the original contract. */
    private String idempotencyKey;

    public static class ClauseRequest {
        @NotBlank(message = "clause heading is required")
        private String heading;

        @NotBlank(message = "clause text is required")
        private String text;

        public String getHeading() { return heading; }
        public void setHeading(String heading) { this.heading = heading; }
        public String getText() { return text; }
        public void setText(String text) { this.text = text; }
    }

    public String getMatterReference() { return matterReference; }
    public void setMatterReference(String matterReference) { this.matterReference = matterReference; }
    public String getTitle() { return title; }
    public void setTitle(String title) { this.title = title; }
    public List<ClauseRequest> getClauses() { return clauses; }
    public void setClauses(List<ClauseRequest> clauses) { this.clauses = clauses; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
