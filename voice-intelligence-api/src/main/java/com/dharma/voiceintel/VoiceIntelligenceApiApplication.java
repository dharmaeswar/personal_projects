package com.dharma.voiceintel;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;

@SpringBootApplication
@EnableAsync
public class VoiceIntelligenceApiApplication {
    public static void main(String[] args) {
        SpringApplication.run(VoiceIntelligenceApiApplication.class, args);
    }
}
