package com.dharma.pbm.qa;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Builds a test summary report (Markdown) from executed test cases grouped by
 * suite type — smoke, regression, integration, API, UAT — with pass rates and
 * a defect list for the failures, mirroring the test-plan / test-summary
 * reporting a QA lead signs off before release.
 */
public class TestSummaryReport {

    public enum Suite { SMOKE, REGRESSION, INTEGRATION, API, UAT }

    public record TestCaseResult(String id, Suite suite, boolean passed, String defectId) {
    }

    public String render(String release, List<TestCaseResult> results) {
        Map<Suite, int[]> bySuite = new LinkedHashMap<>();
        for (Suite suite : Suite.values()) {
            bySuite.put(suite, new int[2]); // [total, passed]
        }
        for (TestCaseResult result : results) {
            int[] counts = bySuite.get(result.suite());
            counts[0]++;
            if (result.passed()) {
                counts[1]++;
            }
        }
        int total = results.size();
        long passed = results.stream().filter(TestCaseResult::passed).count();

        StringBuilder out = new StringBuilder();
        out.append("# Test Summary Report — ").append(release).append("\n\n");
        out.append("| Suite | Total | Passed | Failed | Pass rate |\n");
        out.append("|---|---:|---:|---:|---:|\n");
        bySuite.forEach((suite, counts) -> {
            if (counts[0] > 0) {
                out.append("| ").append(suite)
                        .append(" | ").append(counts[0])
                        .append(" | ").append(counts[1])
                        .append(" | ").append(counts[0] - counts[1])
                        .append(" | ").append(String.format("%.1f%%", 100.0 * counts[1] / counts[0]))
                        .append(" |\n");
            }
        });
        out.append("\nOverall: ").append(passed).append("/").append(total)
                .append(" passed (")
                .append(total == 0 ? "0.0" : String.format("%.1f", 100.0 * passed / total))
                .append("%).\n");

        List<TestCaseResult> failures = results.stream().filter(r -> !r.passed()).toList();
        if (!failures.isEmpty()) {
            out.append("\n## Defects\n\n");
            for (TestCaseResult failure : failures) {
                out.append("- ").append(failure.id()).append(" (").append(failure.suite())
                        .append(") — defect ").append(failure.defectId() == null ? "unfiled" : failure.defectId())
                        .append("\n");
            }
        }
        out.append("\nSign-off: ").append(failures.isEmpty() ? "READY" : "BLOCKED by open defects").append("\n");
        return out.toString();
    }
}
