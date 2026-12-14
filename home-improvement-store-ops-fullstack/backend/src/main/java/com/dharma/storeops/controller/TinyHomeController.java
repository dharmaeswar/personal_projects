package com.dharma.storeops.controller;

import com.dharma.storeops.tinyhomes.TinyHomeQuoteService;
import java.util.List;
import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Tiny Homes configurator REST endpoints; synthetic demo data only. */
@RestController
@RequestMapping("/api/tiny-homes")
public class TinyHomeController {
    private final TinyHomeQuoteService service = new TinyHomeQuoteService();

    public record QuoteRequest(String modelId, List<String> optionIds,
                               String foundation, int distanceMiles) {}

    @GetMapping("/models")
    public Map<String, Object> models() {
        return Map.of("models", TinyHomeQuoteService.MODELS.values(),
                      "options", TinyHomeQuoteService.OPTIONS.values());
    }

    @PostMapping("/quote")
    public ResponseEntity<?> quote(@RequestBody QuoteRequest request) {
        try {
            return ResponseEntity.ok(service.quote(request.modelId(), request.optionIds(),
                    request.foundation(), request.distanceMiles()));
        } catch (IllegalArgumentException e) {
            return ResponseEntity.badRequest().body(Map.of("error", e.getMessage()));
        }
    }
}
