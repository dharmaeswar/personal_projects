package com.dharma.telecom.order.service;

import com.dharma.telecom.order.model.Order;
import org.springframework.stereotype.Component;

import java.util.concurrent.atomic.AtomicInteger;

/**
 * Simulated downstream provisioning system. Test/demo control: fail the next
 * N calls (to exercise retry), then succeed; or fail every call (to trip the
 * circuit breaker). Never used in production — it models the downstream
 * contract, not a real provisioning system.
 */
@Component
public class SimulatedProvisioningClient implements ProvisioningClient {

    private final AtomicInteger failuresRemaining = new AtomicInteger(0);
    private volatile boolean failAlways = false;
    private volatile boolean failWithTimeout = true;

    public void failNext(int times) {
        failuresRemaining.set(times);
    }

    public void setFailAlways(boolean failAlways) {
        this.failAlways = failAlways;
    }

    public void setFailWithTimeout(boolean failWithTimeout) {
        this.failWithTimeout = failWithTimeout;
    }

    public void reset() {
        failuresRemaining.set(0);
        failAlways = false;
        failWithTimeout = true;
    }

    @Override
    public void provision(Order order) throws ProvisioningException {
        if (failAlways || failuresRemaining.getAndDecrement() > 0) {
            if (failWithTimeout) {
                throw new ProvisioningException("provisioning timed out after 2000ms", true);
            }
            throw new ProvisioningException("provisioning returned HTTP 500", false);
        }
        // Success: the order is provisioned downstream. Nothing to persist here;
        // the in-memory order store is the source of truth for this demo service.
    }
}
