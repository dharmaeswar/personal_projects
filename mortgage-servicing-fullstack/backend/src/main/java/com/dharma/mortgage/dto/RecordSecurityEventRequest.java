package com.dharma.mortgage.dto;

import com.dharma.mortgage.model.SecurityEventType;
import com.dharma.mortgage.model.SecuritySeverity;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

public class RecordSecurityEventRequest {
    @NotNull(message = "type is required")
    private SecurityEventType type;

    @NotNull(message = "severity is required")
    private SecuritySeverity severity;

    @NotBlank(message = "source is required")
    @Size(max = 100, message = "source must be at most 100 characters")
    private String source;

    @NotBlank(message = "detail is required")
    @Size(max = 500, message = "detail must be at most 500 characters")
    private String detail;

    public SecurityEventType getType() { return type; }
    public void setType(SecurityEventType type) { this.type = type; }
    public SecuritySeverity getSeverity() { return severity; }
    public void setSeverity(SecuritySeverity severity) { this.severity = severity; }
    public String getSource() { return source; }
    public void setSource(String source) { this.source = source; }
    public String getDetail() { return detail; }
    public void setDetail(String detail) { this.detail = detail; }
}
