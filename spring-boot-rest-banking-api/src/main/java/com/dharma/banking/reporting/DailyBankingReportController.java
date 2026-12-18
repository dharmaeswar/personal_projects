package com.dharma.banking.reporting;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Read-only aggregate reporting endpoint for banking operations. */
@RestController
@RequestMapping("/api/reports")
public class DailyBankingReportController {
    private final DailyBankingReportService service;

    public DailyBankingReportController(DailyBankingReportService service) {
        this.service = service;
    }

    @GetMapping("/daily-banking")
    public DailyBankingReport dailyBankingReport() {
        return service.dailyReport();
    }
}
