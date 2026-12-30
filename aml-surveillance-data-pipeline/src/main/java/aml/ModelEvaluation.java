package aml;

import java.io.IOException;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Model performance assessment and ongoing monitoring for the surveillance
 * detectors — the "performance assessment" and "ongoing monitoring" parts of
 * the model-development lifecycle, plus the evidence behind "reducing false
 * positives".
 *
 * <p>How it works: every account-day in the demo data is hand-labelled per
 * rule in {@code data/evaluation_labels.csv} (1 = a finding is expected,
 * 0 = no finding). The labels were worked out by hand from the input rows —
 * e.g. ACCT-101 made 4 cash deposits of $9,800/$9,500/$9,900/$9,700 on
 * 2026-11-20, each under the $10,000 CTR threshold and totalling $38,900, so
 * STRUCTURING is labelled 1 there and every other rule 0. {@link #evaluate}
 * then scores the detectors against those labels with the standard
 * confusion-matrix counts and precision / recall / F1 / false-positive rate,
 * per rule and overall.
 *
 * <p>The threshold sweep re-runs the detectors at different parameter values
 * and re-scores them, so a reviewer can see the trade-off in plain numbers:
 * tightening a threshold removes alerts, and on this labelled set the alerts
 * it removes are true ones (recall falls, precision stays 1.0). Loosening a
 * threshold adds no alert on this small seeded set — the sweep is honest
 * about that instead of claiming a false-positive reduction it cannot show.
 *
 * <p>Limits, stated plainly: the labelled set is small (8 account-days x
 * 4 rules = 32 cells, 6 expected findings). These numbers describe the
 * detectors on seeded demo data; they are not an estimate of production
 * performance, and the sweep is an illustration of the tuning method, not a
 * production tuning study. A real deployment would label far more
 * account-days, including analyst-confirmed false positives, before moving a
 * threshold.
 */
public final class ModelEvaluation {

    /** The four detector rules, in the order they appear in reports. */
    public static final List<String> RULES =
            List.of("STRUCTURING", "VELOCITY", "HIGH_RISK_CORRIDOR", "ROUND_AMOUNT");

    /** One hand-labelled expectation: this account-day should (1) or should not (0) raise this rule. */
    public record Label(String accountId, LocalDate date, String rule, boolean expected) {
        public String key() {
            return accountId + "|" + date + "|" + rule;
        }
    }

    /** Confusion-matrix counts and rates for one rule (or for all rules combined). */
    public record RuleMetrics(String rule, int tp, int fp, int fn, int tn) {

        public double precision() {
            return tp + fp == 0 ? 0.0 : (double) tp / (tp + fp);
        }

        public double recall() {
            return tp + fn == 0 ? 0.0 : (double) tp / (tp + fn);
        }

        public double f1() {
            double p = precision();
            double r = recall();
            return p + r == 0.0 ? 0.0 : 2 * p * r / (p + r);
        }

        /** False-positive rate: false alarms as a share of all truly-negative cells. */
        public double falsePositiveRate() {
            return fp + tn == 0 ? 0.0 : (double) fp / (fp + tn);
        }
    }

    /** Per-rule metrics plus the overall totals. */
    public record Evaluation(List<RuleMetrics> perRule, RuleMetrics overall) {
    }

    /** One row of a threshold sweep: what the detectors did at that parameter value. */
    public record SweepRow(String parameter, String value, int alerts, int tp, int fp, int fn,
                           double precision, double recall) {
    }

    /** Monitoring counts for one run: volumes in, quarantine rate, alerts by rule and by day. */
    public record MonitoringSummary(int rowsIn, int clean, int quarantined, int alerts,
                                    Map<String, Integer> alertsByRule, Map<LocalDate, Integer> alertsByDay) {
        public double quarantineRate() {
            return rowsIn == 0 ? 0.0 : (double) quarantined / rowsIn;
        }
    }

    private ModelEvaluation() {
    }

    /** Parse a labels CSV (header: account_id,date,rule,expected). */
    public static List<Label> loadLabels(Path csv) throws IOException {
        List<String> lines = Files.readAllLines(csv);
        List<Label> labels = new ArrayList<>();
        for (String line : lines.subList(1, lines.size())) {
            if (line.isBlank()) {
                continue;
            }
            String[] f = line.split(",", -1);
            if (f.length != 4) {
                throw new IllegalArgumentException("expected 4 fields, got " + f.length + ": " + line);
            }
            labels.add(new Label(f[0].trim(), LocalDate.parse(f[1].trim()), f[2].trim(),
                    f[3].trim().equals("1")));
        }
        return labels;
    }

    /**
     * Score detector alerts against hand labels. An alert whose account-day-rule
     * cell is not labelled at all counts as a false positive for its rule, so
     * an unexpected finding can never hide from the score.
     */
    public static Evaluation evaluate(List<Alert> alerts, List<Label> labels) {
        Map<String, Boolean> expectedByKey = new LinkedHashMap<>();
        for (Label l : labels) {
            expectedByKey.put(l.key(), l.expected());
        }
        Map<String, Boolean> alertedByKey = new LinkedHashMap<>();
        for (Alert a : alerts) {
            alertedByKey.put(a.accountId() + "|" + a.date() + "|" + a.rule(), true);
        }
        List<RuleMetrics> perRule = new ArrayList<>();
        int totalTp = 0, totalFp = 0, totalFn = 0, totalTn = 0;
        for (String rule : RULES) {
            int tp = 0, fp = 0, fn = 0, tn = 0;
            for (Label l : labels) {
                if (!l.rule().equals(rule)) {
                    continue;
                }
                boolean alerted = alertedByKey.getOrDefault(l.key(), false);
                if (l.expected() && alerted) {
                    tp++;
                } else if (l.expected()) {
                    fn++;
                } else if (alerted) {
                    fp++;
                } else {
                    tn++;
                }
            }
            // Alerts on cells with no label at all are false positives for their rule.
            for (Alert a : alerts) {
                if (a.rule().equals(rule) && !expectedByKey.containsKey(
                        a.accountId() + "|" + a.date() + "|" + a.rule())) {
                    fp++;
                }
            }
            perRule.add(new RuleMetrics(rule, tp, fp, fn, tn));
            totalTp += tp;
            totalFp += fp;
            totalFn += fn;
            totalTn += tn;
        }
        return new Evaluation(perRule, new RuleMetrics("OVERALL", totalTp, totalFp, totalFn, totalTn));
    }

    /** Re-run the detectors at several structuring-total thresholds and re-score each run. */
    public static List<SweepRow> sweepStructuringTotal(List<Transaction> clean, List<Label> labels,
                                                        BigDecimal... totals) {
        List<SweepRow> rows = new ArrayList<>();
        for (BigDecimal total : totals) {
            List<Alert> alerts = Detectors.runAll(clean, 1,
                    new Detectors.Thresholds(total, Detectors.VELOCITY_MIN_TXNS));
            Evaluation eval = evaluate(alerts, labels);
            RuleMetrics m = eval.overall();
            rows.add(new SweepRow("structuring_total", "$" + total.toPlainString(),
                    alerts.size(), m.tp(), m.fp(), m.fn(), m.precision(), m.recall()));
        }
        return rows;
    }

    /** Re-run the detectors at several velocity minimum-transaction counts and re-score each run. */
    public static List<SweepRow> sweepVelocityMin(List<Transaction> clean, List<Label> labels, int... mins) {
        List<SweepRow> rows = new ArrayList<>();
        for (int min : mins) {
            List<Alert> alerts = Detectors.runAll(clean, 1,
                    new Detectors.Thresholds(Detectors.STRUCTURING_TOTAL, min));
            Evaluation eval = evaluate(alerts, labels);
            RuleMetrics m = eval.overall();
            rows.add(new SweepRow("velocity_min_txns", Integer.toString(min),
                    alerts.size(), m.tp(), m.fp(), m.fn(), m.precision(), m.recall()));
        }
        return rows;
    }

    /** Build the monitoring counts for one run from its inputs and alerts. */
    public static MonitoringSummary monitoring(int rowsIn, int clean, int quarantined, List<Alert> alerts) {
        Map<String, Integer> byRule = new TreeMap<>();
        Map<LocalDate, Integer> byDay = new TreeMap<>();
        for (Alert a : alerts) {
            byRule.merge(a.rule(), 1, Integer::sum);
            byDay.merge(a.date(), 1, Integer::sum);
        }
        return new MonitoringSummary(rowsIn, clean, quarantined, alerts.size(), byRule, byDay);
    }

    private static String fmt(double v) {
        return String.format("%.3f", v);
    }

    /** Plain-text report: per-rule metrics, both sweeps, and the monitoring summary. */
    public static String report(Evaluation eval, List<SweepRow> structSweep, List<SweepRow> velSweep,
                                MonitoringSummary mon) {
        StringBuilder sb = new StringBuilder();
        sb.append("MODEL EVALUATION — AML SURVEILLANCE DETECTORS\n");
        sb.append("Labels: data/evaluation_labels.csv (hand-labelled account-day x rule cells).\n\n");
        sb.append("PER-RULE PERFORMANCE (defaults)\n");
        sb.append(String.format("%-20s %3s %3s %3s %3s %10s %10s %10s %10s%n",
                "rule", "TP", "FP", "FN", "TN", "precision", "recall", "F1", "FPR"));
        for (RuleMetrics m : eval.perRule()) {
            sb.append(String.format("%-20s %3d %3d %3d %3d %10s %10s %10s %10s%n",
                    m.rule(), m.tp(), m.fp(), m.fn(), m.tn(),
                    fmt(m.precision()), fmt(m.recall()), fmt(m.f1()), fmt(m.falsePositiveRate())));
        }
        RuleMetrics o = eval.overall();
        sb.append(String.format("%-20s %3d %3d %3d %3d %10s %10s %10s %10s%n",
                "OVERALL", o.tp(), o.fp(), o.fn(), o.tn(),
                fmt(o.precision()), fmt(o.recall()), fmt(o.f1()), fmt(o.falsePositiveRate())));
        sb.append("\nTHRESHOLD SWEEP — STRUCTURING TOTAL\n");
        sb.append(String.format("%-20s %8s %6s %4s %4s %4s %10s %10s%n",
                "parameter", "value", "alerts", "TP", "FP", "FN", "precision", "recall"));
        for (SweepRow r : structSweep) {
            sb.append(String.format("%-20s %8s %6d %4d %4d %4d %10s %10s%n",
                    r.parameter(), r.value(), r.alerts(), r.tp(), r.fp(), r.fn(),
                    fmt(r.precision()), fmt(r.recall())));
        }
        sb.append("\nTHRESHOLD SWEEP — VELOCITY MIN TRANSACTIONS\n");
        sb.append(String.format("%-20s %8s %6s %4s %4s %4s %10s %10s%n",
                "parameter", "value", "alerts", "TP", "FP", "FN", "precision", "recall"));
        for (SweepRow r : velSweep) {
            sb.append(String.format("%-20s %8s %6d %4d %4d %4d %10s %10s%n",
                    r.parameter(), r.value(), r.alerts(), r.tp(), r.fp(), r.fn(),
                    fmt(r.precision()), fmt(r.recall())));
        }
        sb.append("\nONGOING MONITORING — THIS RUN\n");
        sb.append("rows in: ").append(mon.rowsIn())
                .append(", clean: ").append(mon.clean())
                .append(", quarantined: ").append(mon.quarantined())
                .append(" (quarantine rate ").append(fmt(mon.quarantineRate())).append(")\n");
        sb.append("alerts: ").append(mon.alerts()).append("  by rule: ").append(mon.alertsByRule()).append("\n");
        sb.append("alerts by day: ").append(mon.alertsByDay()).append("\n");
        sb.append("\nNote: labelled set is small (8 account-days x 4 rules = 32 cells, 6 expected\n");
        sb.append("findings) on synthetic seeded data. Loosening a threshold adds no alert here,\n");
        sb.append("so this sweep shows the cost of tightening (missed true alerts) but cannot\n");
        sb.append("measure false-positive reduction on this set. Do not read these numbers as\n");
        sb.append("production performance.\n");
        return sb.toString();
    }

    /**
     * Demo: run the pipeline over both feeds, score the detectors against the
     * hand labels, sweep both thresholds, write output/model_evaluation.txt.
     * Usage: java -cp out aml.ModelEvaluation [batch-file] [micro-batch-file] [labels-file]
     */
    public static void main(String[] args) throws IOException {
        Path batchFile = Path.of(args.length > 0 ? args[0] : "data/transactions_batch1.csv");
        Path microFile = Path.of(args.length > 1 ? args[1] : "data/transactions_batch2.csv");
        Path labelsFile = Path.of(args.length > 2 ? args[2] : "data/evaluation_labels.csv");

        List<Transaction> allClean = new ArrayList<>();
        int totalRows = 0;
        int quarantined = 0;
        for (Path file : List.of(batchFile, microFile)) {
            List<String> lines = Files.readAllLines(file);
            List<String> rows = lines.subList(1, lines.size());
            totalRows += rows.size();
            DataQuality.Result checked = DataQuality.check(rows);
            allClean.addAll(checked.clean());
            quarantined += checked.quarantined().size();
        }
        List<Alert> alerts = Detectors.runAll(allClean);
        List<Label> labels = loadLabels(labelsFile);
        Evaluation eval = evaluate(alerts, labels);
        List<SweepRow> structSweep = sweepStructuringTotal(allClean, labels,
                new BigDecimal("20000"), new BigDecimal("25000"),
                new BigDecimal("30000"), new BigDecimal("35000"));
        List<SweepRow> velSweep = sweepVelocityMin(allClean, labels, 5, 6, 7);
        MonitoringSummary mon = monitoring(totalRows, allClean.size(), quarantined, alerts);
        String text = report(eval, structSweep, velSweep, mon);
        Path out = Path.of("output/model_evaluation.txt");
        Files.createDirectories(out.getParent());
        Files.writeString(out, text);
        System.out.print(text);
        System.out.println("Report written to output/model_evaluation.txt");
    }
}
