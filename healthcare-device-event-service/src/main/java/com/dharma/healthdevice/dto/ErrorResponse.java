package com.dharma.healthdevice.dto;

/** Error body returned for every failed request; never a stack trace. */
public record ErrorResponse(String error, String detail) {
}
