package com.dharma.voiceintel.repository;

import com.dharma.voiceintel.model.CallRecord;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import org.springframework.stereotype.Repository;

@Repository
public class InMemoryCallRepository implements CallRepository {
    private final ConcurrentMap<String, CallRecord> store = new ConcurrentHashMap<>();
    private final ConcurrentMap<String, String> idempotencyKeys = new ConcurrentHashMap<>();

    @Override
    public CallRecord save(CallRecord call) {
        store.put(call.getId(), call);
        return call;
    }

    @Override
    public Optional<CallRecord> findById(String id) {
        return Optional.ofNullable(store.get(id));
    }

    @Override
    public List<CallRecord> findAll() {
        return new ArrayList<>(store.values());
    }

    @Override
    public Optional<String> findCallIdByIdempotencyKey(String key) {
        return Optional.ofNullable(idempotencyKeys.get(key));
    }

    @Override
    public void saveIdempotencyKey(String key, String callId) {
        idempotencyKeys.put(key, callId);
    }
}
