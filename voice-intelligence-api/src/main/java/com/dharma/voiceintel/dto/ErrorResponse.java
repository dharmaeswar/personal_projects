package com.dharma.voiceintel.dto;

import java.util.List;

/** One error shape for every failure: HTTP status, short error, and detail list. */
public record ErrorResponse(int status, String error, List<String> details) {
}
