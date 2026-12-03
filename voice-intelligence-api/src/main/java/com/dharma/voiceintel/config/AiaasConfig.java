package com.dharma.voiceintel.config;

import com.dharma.voiceintel.aiaas.AiaasClient;
import com.dharma.voiceintel.aiaas.ResilientAiaasClient;
import com.dharma.voiceintel.aiaas.SimulatedAiaasClient;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * The AI-service bean is the simulated provider wrapped in retry + circuit breaker.
 * Swapping in a real provider means replacing SimulatedAiaasClient with a client that
 * calls that provider's API; the retry/breaker wrapper and the service stay unchanged.
 */
@Configuration
public class AiaasConfig {

    @Bean
    public AiaasClient aiaasClient(SimulatedAiaasClient simulated) {
        return new ResilientAiaasClient(simulated);
    }
}
