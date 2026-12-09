package com.dharma.pbm.repository;

import com.dharma.pbm.model.Claim;
import java.util.Collection;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Repository;

@Repository
public class ClaimRepository {

    private final ConcurrentHashMap<String, Claim> store = new ConcurrentHashMap<>();

    /** Stores the claim only if no claim with this id exists yet. Returns false on duplicate. */
    public boolean saveIfAbsent(Claim claim) {
        return store.putIfAbsent(claim.getClaimId(), claim) == null;
    }

    public Optional<Claim> findById(String claimId) {
        return Optional.ofNullable(store.get(claimId));
    }

    public Collection<Claim> findAll() {
        return store.values();
    }
}
