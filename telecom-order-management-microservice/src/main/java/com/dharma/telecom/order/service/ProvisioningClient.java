package com.dharma.telecom.order.service;

import com.dharma.telecom.order.model.Order;

/** Downstream provisioning step. The production implementation would call the
 *  provisioning system over HTTP; the simulated one below stands in for it so
 *  the retry and circuit-breaker behavior can be exercised with no network. */
public interface ProvisioningClient {
    void provision(Order order) throws ProvisioningException;

    class ProvisioningException extends RuntimeException {
        private final boolean timeout;

        public ProvisioningException(String message, boolean timeout) {
            super(message);
            this.timeout = timeout;
        }

        /** True when the downstream call timed out (retryable); false is a 5xx-style failure. */
        public boolean isTimeout() {
            return timeout;
        }
    }
}
