package com.dharma.mortgage.dto;

import jakarta.validation.constraints.NotNull;
import java.time.LocalDate;

public class RecordReviewRequest {
    @NotNull(message = "reviewDate is required")
    private LocalDate reviewDate;

    public LocalDate getReviewDate() { return reviewDate; }
    public void setReviewDate(LocalDate reviewDate) { this.reviewDate = reviewDate; }
}
