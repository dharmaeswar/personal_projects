package com.dharma.mortgage.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public class CreateSupportTicketRequest {
    @NotBlank(message = "memberRef is required")
    @Size(max = 64, message = "memberRef must be at most 64 characters")
    private String memberRef;

    @NotBlank(message = "message is required")
    @Size(max = 1000, message = "message must be at most 1000 characters")
    private String message;

    public String getMemberRef() { return memberRef; }
    public void setMemberRef(String memberRef) { this.memberRef = memberRef; }
    public String getMessage() { return message; }
    public void setMessage(String message) { this.message = message; }
}
