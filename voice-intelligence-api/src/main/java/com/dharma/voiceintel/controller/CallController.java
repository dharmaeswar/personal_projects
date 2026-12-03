package com.dharma.voiceintel.controller;

import com.dharma.voiceintel.dto.CallResponse;
import com.dharma.voiceintel.dto.CreateCallRequest;
import com.dharma.voiceintel.dto.IntelligenceResponse;
import com.dharma.voiceintel.model.CallRecord;
import com.dharma.voiceintel.model.CallStatus;
import com.dharma.voiceintel.service.CallMetrics;
import com.dharma.voiceintel.service.CallNotFoundException;
import com.dharma.voiceintel.service.CallProcessingService;
import jakarta.validation.Valid;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** REST API for Voice and Communications Intelligence. */
@RestController
@RequestMapping("/v1")
public class CallController {

    private final CallProcessingService service;

    public CallController(CallProcessingService service) {
        this.service = service;
    }

    /** Ingest a call. Replaying an X-Idempotency-Key returns the original call (200). */
    @PostMapping("/calls")
    public ResponseEntity<CallResponse> createCall(
            @Valid @RequestBody CreateCallRequest request,
            @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey) {
        boolean replay = idempotencyKey != null && !idempotencyKey.isBlank()
                && service.findByIdempotencyKey(idempotencyKey).isPresent();
        CallRecord call = service.createCall(request, idempotencyKey);
        if (replay) {
            return ResponseEntity.ok()
                    .header("X-Idempotent-Replay", "true")
                    .body(CallResponse.from(call));
        }
        return ResponseEntity.status(HttpStatus.CREATED).body(CallResponse.from(call));
    }

    @GetMapping("/calls/{id}")
    public CallResponse getCall(@PathVariable String id) {
        return CallResponse.from(service.getCall(id));
    }

    @GetMapping("/calls")
    public Map<String, Object> listCalls(
            @RequestParam Optional<CallStatus> status,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        size = Math.min(Math.max(size, 1), 100);
        page = Math.max(page, 0);
        List<CallResponse> calls = service.listCalls(status, page, size).stream()
                .map(CallResponse::from)
                .toList();
        return Map.of("calls", calls, "page", page, "size", size,
                "total", service.countCalls(status));
    }

    /** Queue transcription + analysis; poll GET /v1/calls/{id} until status is READY. */
    @PostMapping("/calls/{id}/analyze")
    public ResponseEntity<Map<String, Object>> analyze(@PathVariable String id) {
        CallRecord call = service.getCall(id);
        service.analyzeAsync(id);
        return ResponseEntity.accepted()
                .body(Map.of("id", call.getId(), "status", call.getStatus().name(),
                        "message", "Analysis queued; poll GET /v1/calls/" + call.getId()));
    }

    /** The extracted intelligence for a READY call; 409 while it is still processing. */
    @GetMapping("/calls/{id}/intelligence")
    public ResponseEntity<IntelligenceResponse> intelligence(@PathVariable String id) {
        CallRecord call = service.getCall(id);
        if (call.getIntelligence() == null) {
            throw new IllegalStateException("Call " + id + " is " + call.getStatus()
                    + "; intelligence is available only once status is READY");
        }
        return ResponseEntity.ok(IntelligenceResponse.from(id, call.getIntelligence()));
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        return Map.of("status", "UP", "calls", service.countCalls(Optional.empty()));
    }

    @GetMapping("/metrics")
    public Map<String, Object> metrics() {
        CallMetrics m = service.getMetrics();
        return Map.of(
                "callsCreated", m.getCallsCreated(),
                "callsProcessed", m.getCallsProcessed(),
                "callsFailed", m.getCallsFailed(),
                "idempotentReplays", m.getIdempotentReplays());
    }
}
