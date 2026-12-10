package com.dharma.pbm;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.dharma.pbm.qa.TestSummaryReport;
import com.dharma.pbm.qa.TestSummaryReport.Suite;
import com.dharma.pbm.qa.TestSummaryReport.TestCaseResult;
import java.util.List;
import org.junit.jupiter.api.Test;

class TestSummaryReportTest {

    private final TestSummaryReport report = new TestSummaryReport();

    @Test
    void allPassingReleaseIsReadyForSignOff() {
        String md = report.render("2026.12", List.of(
                new TestCaseResult("TC-1", Suite.SMOKE, true, null),
                new TestCaseResult("TC-2", Suite.API, true, null),
                new TestCaseResult("TC-3", Suite.REGRESSION, true, null)));
        assertTrue(md.contains("Overall: 3/3 passed (100.0%)"));
        assertTrue(md.contains("Sign-off: READY"));
        assertFalse(md.contains("## Defects"));
    }

    @Test
    void failuresBlockSignOffAndListDefects() {
        String md = report.render("2026.12", List.of(
                new TestCaseResult("TC-1", Suite.SMOKE, true, null),
                new TestCaseResult("TC-2", Suite.UAT, false, "DEF-42"),
                new TestCaseResult("TC-3", Suite.UAT, true, null),
                new TestCaseResult("TC-4", Suite.API, false, null)));
        assertTrue(md.contains("| UAT | 2 | 1 | 1 | 50.0% |"));
        assertTrue(md.contains("Overall: 2/4 passed (50.0%)"));
        assertTrue(md.contains("TC-2 (UAT) — defect DEF-42"));
        assertTrue(md.contains("TC-4 (API) — defect unfiled"));
        assertTrue(md.contains("Sign-off: BLOCKED by open defects"));
    }

    @Test
    void emptyRunRendersZeroPassRate() {
        String md = report.render("2026.12", List.of());
        assertTrue(md.contains("Overall: 0/0 passed (0.0%)"));
    }
}
