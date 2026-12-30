package aml;

import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.ArrayList;
import java.util.List;

/**
 * Test harness for ModelEvaluation. Plain JDK, no test framework dependency:
 * each check is an assertion run with `java -ea`, and the runner prints a
 * pass/fail count. Every expected value below was hand-computed from the
 * input rows in the test itself — no value was copied from a program run.
 *
 * Run: ./build.sh  (compiles main + tests, runs this harness after AmlPipelineTest)
 */
public final class ModelEvaluationTest {

    private static int passed = 0;
    private static int failed = 0;

    private static void check(String name, boolean cond) {
        if (cond) {
            passed++;
            System.out.println("  PASS " + name);
        } else {
            failed++;
            System.out.println("  FAIL " + name);
        }
    }

    private static void checkDouble(String name, double actual, double expected) {
        check(name + " (got " + actual + ", want " + expected + ")",
                Math.abs(actual - expected) < 1e-9);
    }

    private static Transaction txn(String id, String acct, String date, String time,
                                   String type, String amount, String channel, String cpty) {
        return new Transaction(id, acct, LocalDate.parse(date), LocalTime.parse(time),
                type, new BigDecimal(amount), "USD", channel, "US", cpty);
    }

    private static ModelEvaluation.Label label(String acct, String date, String rule, boolean expected) {
        return new ModelEvaluation.Label(acct, LocalDate.parse(date), rule, expected);
    }

    public static void main(String[] args) throws Exception {
        testEvaluatePerfect();
        testEvaluateFalsePositive();
        testEvaluateMissedAlert();
        testUnlabeledAlertCountsAsFalsePositive();
        testSweepStructuringTotal();
        testSweepVelocityMin();
        testLoadLabels();
        testMetricsEdgeCases();
        testMonitoringSummary();

        System.out.println("\n" + passed + " passed, " + failed + " failed");
        if (failed > 0) {
            System.exit(1);
        }
    }

    private static void testEvaluatePerfect() {
        // ACCT-101 day: 4 cash deposits 9800+9500+9900+9700 = 38,900 -> STRUCTURING fires.
        // ACCT-105 day: 1 deposit, 1 payment, 1 withdrawal -> nothing fires.
        // Labels: 2 account-days x 4 rules = 8 cells, 1 expected positive.
        List<Transaction> txns = List.of(
                txn("T1", "A1", "2026-11-20", "09:05", "DEPOSIT", "9800", "BRANCH", "US"),
                txn("T2", "A1", "2026-11-20", "10:20", "DEPOSIT", "9500", "BRANCH", "US"),
                txn("T3", "A1", "2026-11-20", "13:40", "DEPOSIT", "9900", "BRANCH", "US"),
                txn("T4", "A1", "2026-11-20", "15:55", "DEPOSIT", "9700", "BRANCH", "US"),
                txn("T5", "A2", "2026-11-22", "09:00", "DEPOSIT", "2500", "BRANCH", "US"),
                txn("T6", "A2", "2026-11-22", "11:30", "PAYMENT", "180", "ONLINE", "US"),
                txn("T7", "A2", "2026-11-22", "15:00", "WITHDRAWAL", "400", "BRANCH", "US"));
        List<ModelEvaluation.Label> labels = new ArrayList<>();
        for (String rule : ModelEvaluation.RULES) {
            labels.add(label("A1", "2026-11-20", rule, rule.equals("STRUCTURING")));
            labels.add(label("A2", "2026-11-22", rule, false));
        }
        ModelEvaluation.Evaluation eval = ModelEvaluation.evaluate(Detectors.runAll(txns), labels);
        ModelEvaluation.RuleMetrics o = eval.overall();
        check("evaluate perfect: TP 1", o.tp() == 1);
        check("evaluate perfect: FP 0", o.fp() == 0);
        check("evaluate perfect: FN 0", o.fn() == 0);
        check("evaluate perfect: TN 7", o.tn() == 7);
        checkDouble("evaluate perfect: precision 1.0", o.precision(), 1.0);
        checkDouble("evaluate perfect: recall 1.0", o.recall(), 1.0);
        checkDouble("evaluate perfect: F1 1.0", o.f1(), 1.0);
        checkDouble("evaluate perfect: FPR 0.0", o.falsePositiveRate(), 0.0);
        ModelEvaluation.RuleMetrics struct = eval.perRule().get(0);
        check("evaluate perfect: STRUCTURING TP 1", struct.tp() == 1 && struct.tn() == 1);
    }

    private static void testEvaluateFalsePositive() {
        // 6 payments in 31 minutes fire VELOCITY, but the label says no finding is expected.
        List<Transaction> txns = List.of(
                txn("B1", "A3", "2026-11-23", "10:00", "PAYMENT", "250", "ONLINE", "US"),
                txn("B2", "A3", "2026-11-23", "10:05", "PAYMENT", "310", "ONLINE", "US"),
                txn("B3", "A3", "2026-11-23", "10:11", "PAYMENT", "190", "ONLINE", "US"),
                txn("B4", "A3", "2026-11-23", "10:18", "PAYMENT", "420", "ONLINE", "US"),
                txn("B5", "A3", "2026-11-23", "10:24", "PAYMENT", "260", "ONLINE", "US"),
                txn("B6", "A3", "2026-11-23", "10:31", "PAYMENT", "380", "ONLINE", "US"));
        List<ModelEvaluation.Label> labels = new ArrayList<>();
        for (String rule : ModelEvaluation.RULES) {
            labels.add(label("A3", "2026-11-23", rule, false));
        }
        ModelEvaluation.RuleMetrics o =
                ModelEvaluation.evaluate(Detectors.runAll(txns), labels).overall();
        check("evaluate false positive: FP 1", o.fp() == 1);
        check("evaluate false positive: TP 0", o.tp() == 0);
        check("evaluate false positive: TN 3", o.tn() == 3);
        checkDouble("evaluate false positive: precision 0.0", o.precision(), 0.0);
        checkDouble("evaluate false positive: recall 0.0 (no positives)", o.recall(), 0.0);
        checkDouble("evaluate false positive: FPR 1/4", o.falsePositiveRate(), 0.25);
    }

    private static void testEvaluateMissedAlert() {
        // 3 deposits totalling 29,400 are labelled STRUCTURING, but a $30,000
        // threshold misses them: FN 1, recall 0.0.
        List<Transaction> txns = List.of(
                txn("C1", "A4", "2026-11-23", "09:10", "DEPOSIT", "9900", "BRANCH", "US"),
                txn("C2", "A4", "2026-11-23", "11:25", "DEPOSIT", "9800", "BRANCH", "US"),
                txn("C3", "A4", "2026-11-23", "14:40", "DEPOSIT", "9700", "BRANCH", "US"));
        List<ModelEvaluation.Label> labels = new ArrayList<>();
        for (String rule : ModelEvaluation.RULES) {
            labels.add(label("A4", "2026-11-23", rule, rule.equals("STRUCTURING")));
        }
        List<Alert> alerts = Detectors.runAll(txns, 1,
                new Detectors.Thresholds(new BigDecimal("30000"), Detectors.VELOCITY_MIN_TXNS));
        ModelEvaluation.RuleMetrics o = ModelEvaluation.evaluate(alerts, labels).overall();
        check("evaluate missed alert: 0 alerts at $30k", alerts.isEmpty());
        check("evaluate missed alert: FN 1", o.fn() == 1);
        checkDouble("evaluate missed alert: recall 0.0", o.recall(), 0.0);
    }

    private static void testUnlabeledAlertCountsAsFalsePositive() {
        // An alert on a cell with no label at all still counts as a false positive.
        List<Transaction> txns = List.of(
                txn("T1", "A1", "2026-11-20", "09:05", "DEPOSIT", "9800", "BRANCH", "US"),
                txn("T2", "A1", "2026-11-20", "10:20", "DEPOSIT", "9500", "BRANCH", "US"),
                txn("T3", "A1", "2026-11-20", "13:40", "DEPOSIT", "9900", "BRANCH", "US"),
                txn("T4", "A1", "2026-11-20", "15:55", "DEPOSIT", "9700", "BRANCH", "US"));
        ModelEvaluation.RuleMetrics o =
                ModelEvaluation.evaluate(Detectors.runAll(txns), List.of()).overall();
        check("unlabeled alert: FP 1", o.fp() == 1);
        check("unlabeled alert: TP 0", o.tp() == 0);
    }

    private static void testSweepStructuringTotal() {
        // Same 3-deposit day totalling 29,400, labelled STRUCTURING.
        List<Transaction> txns = List.of(
                txn("C1", "A4", "2026-11-23", "09:10", "DEPOSIT", "9900", "BRANCH", "US"),
                txn("C2", "A4", "2026-11-23", "11:25", "DEPOSIT", "9800", "BRANCH", "US"),
                txn("C3", "A4", "2026-11-23", "14:40", "DEPOSIT", "9700", "BRANCH", "US"));
        List<ModelEvaluation.Label> labels = new ArrayList<>();
        for (String rule : ModelEvaluation.RULES) {
            labels.add(label("A4", "2026-11-23", rule, rule.equals("STRUCTURING")));
        }
        List<ModelEvaluation.SweepRow> rows = ModelEvaluation.sweepStructuringTotal(txns, labels,
                new BigDecimal("20000"), new BigDecimal("25000"),
                new BigDecimal("30000"), new BigDecimal("35000"));
        check("sweep structuring: 4 rows", rows.size() == 4);
        check("sweep structuring: $20k fires", rows.get(0).alerts() == 1 && rows.get(0).tp() == 1);
        check("sweep structuring: $25k fires", rows.get(1).alerts() == 1 && rows.get(1).tp() == 1);
        check("sweep structuring: $30k misses", rows.get(2).alerts() == 0 && rows.get(2).fn() == 1);
        check("sweep structuring: $35k misses", rows.get(3).alerts() == 0 && rows.get(3).fn() == 1);
        checkDouble("sweep structuring: recall 1.0 at $25k", rows.get(1).recall(), 1.0);
        checkDouble("sweep structuring: recall 0.0 at $30k", rows.get(2).recall(), 0.0);
    }

    private static void testSweepVelocityMin() {
        // 6 payments in 31 minutes, labelled VELOCITY.
        List<Transaction> txns = List.of(
                txn("B1", "A3", "2026-11-23", "10:00", "PAYMENT", "250", "ONLINE", "US"),
                txn("B2", "A3", "2026-11-23", "10:05", "PAYMENT", "310", "ONLINE", "US"),
                txn("B3", "A3", "2026-11-23", "10:11", "PAYMENT", "190", "ONLINE", "US"),
                txn("B4", "A3", "2026-11-23", "10:18", "PAYMENT", "420", "ONLINE", "US"),
                txn("B5", "A3", "2026-11-23", "10:24", "PAYMENT", "260", "ONLINE", "US"),
                txn("B6", "A3", "2026-11-23", "10:31", "PAYMENT", "380", "ONLINE", "US"));
        List<ModelEvaluation.Label> labels = new ArrayList<>();
        for (String rule : ModelEvaluation.RULES) {
            labels.add(label("A3", "2026-11-23", rule, rule.equals("VELOCITY")));
        }
        List<ModelEvaluation.SweepRow> rows = ModelEvaluation.sweepVelocityMin(txns, labels, 5, 6, 7);
        check("sweep velocity: 3 rows", rows.size() == 3);
        check("sweep velocity: min 5 fires", rows.get(0).alerts() == 1 && rows.get(0).tp() == 1);
        check("sweep velocity: min 6 fires", rows.get(1).alerts() == 1 && rows.get(1).tp() == 1);
        check("sweep velocity: min 7 misses", rows.get(2).alerts() == 0 && rows.get(2).fn() == 1);
    }

    private static void testLoadLabels() throws Exception {
        Path tmp = Files.createTempFile("labels", ".csv");
        Files.writeString(tmp, "account_id,date,rule,expected\n"
                + "ACCT-9,2026-11-20,STRUCTURING,1\n"
                + "ACCT-9,2026-11-20,VELOCITY,0\n");
        List<ModelEvaluation.Label> labels = ModelEvaluation.loadLabels(tmp);
        check("load labels: 2 rows", labels.size() == 2);
        check("load labels: first is expected STRUCTURING",
                labels.get(0).accountId().equals("ACCT-9")
                        && labels.get(0).rule().equals("STRUCTURING") && labels.get(0).expected());
        check("load labels: second is not expected",
                labels.get(1).rule().equals("VELOCITY") && !labels.get(1).expected());
        Files.deleteIfExists(tmp);
    }

    private static void testMetricsEdgeCases() {
        ModelEvaluation.RuleMetrics empty = new ModelEvaluation.RuleMetrics("NONE", 0, 0, 0, 0);
        checkDouble("metrics edge: precision 0.0 with no alerts", empty.precision(), 0.0);
        checkDouble("metrics edge: recall 0.0 with no positives", empty.recall(), 0.0);
        checkDouble("metrics edge: F1 0.0", empty.f1(), 0.0);
        checkDouble("metrics edge: FPR 0.0", empty.falsePositiveRate(), 0.0);
        // 1 TP, 1 FP, 1 FN: precision 0.5, recall 0.5, F1 0.5.
        ModelEvaluation.RuleMetrics half = new ModelEvaluation.RuleMetrics("X", 1, 1, 1, 1);
        checkDouble("metrics edge: precision 0.5", half.precision(), 0.5);
        checkDouble("metrics edge: recall 0.5", half.recall(), 0.5);
        checkDouble("metrics edge: F1 0.5", half.f1(), 0.5);
        checkDouble("metrics edge: FPR 0.5", half.falsePositiveRate(), 0.5);
    }

    private static void testMonitoringSummary() {
        List<Alert> alerts = List.of(
                new Alert("AL-1", "A1", LocalDate.parse("2026-11-20"), "STRUCTURING", "HIGH",
                        new BigDecimal("38900"), 4, "detail"),
                new Alert("AL-2", "A2", LocalDate.parse("2026-11-21"), "VELOCITY", "MEDIUM",
                        BigDecimal.ZERO, 6, "detail"),
                new Alert("AL-3", "A2", LocalDate.parse("2026-11-21"), "ROUND_AMOUNT", "MEDIUM",
                        new BigDecimal("15000"), 3, "detail"));
        ModelEvaluation.MonitoringSummary mon = ModelEvaluation.monitoring(34, 31, 3, alerts);
        check("monitoring: rows 34", mon.rowsIn() == 34);
        check("monitoring: quarantined 3", mon.quarantined() == 3);
        checkDouble("monitoring: quarantine rate 3/34", mon.quarantineRate(), 3.0 / 34.0);
        check("monitoring: 3 alerts", mon.alerts() == 3);
        check("monitoring: by rule counts",
                mon.alertsByRule().get("STRUCTURING") == 1
                        && mon.alertsByRule().get("VELOCITY") == 1
                        && mon.alertsByRule().get("ROUND_AMOUNT") == 1);
        check("monitoring: by day counts",
                mon.alertsByDay().get(LocalDate.parse("2026-11-20")) == 1
                        && mon.alertsByDay().get(LocalDate.parse("2026-11-21")) == 2);
    }
}
