package com.dharma.voiceintel.repository;

import com.dharma.voiceintel.model.CallRecord;
import java.util.List;
import java.util.Optional;

/** Storage for calls. The demo implementation is in-memory; a real deployment swaps in JPA. */
public interface CallRepository {
    CallRecord save(CallRecord call);
    Optional<CallRecord> findById(String id);
    List<CallRecord> findAll();
    Optional<String> findCallIdByIdempotencyKey(String key);
    void saveIdempotencyKey(String key, String callId);
}
