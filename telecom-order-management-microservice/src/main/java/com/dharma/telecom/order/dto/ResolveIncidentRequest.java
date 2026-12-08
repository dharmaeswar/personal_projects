package com.dharma.telecom.order.dto;

import jakarta.validation.constraints.NotBlank;

public class ResolveIncidentRequest {
    @NotBlank
    private String note;

    public String getNote() {
        return note;
    }

    public void setNote(String note) {
        this.note = note;
    }
}
