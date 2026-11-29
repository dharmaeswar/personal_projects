package cces;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/** Demo run: load the seeded batch + stream feeds, process, print the supervision report. */
public final class Main {
    public static void main(String[] args) throws IOException {
        Path base = Path.of(args.length > 0 ? args[0] : "data");
        ControlService service = new ControlService();
        for (String file : List.of("events_batch.csv", "events_stream.csv")) {
            service.submitAll(load(base.resolve(file)));
        }
        service.processAll();
        System.out.print(service.reportText());
        System.out.println("--- evidence ledger ---");
        for (EvidenceLedger.Entry e : service.ledger().entries()) System.out.println(e);
        Path out = Path.of("out");
        Files.createDirectories(out);
        Files.writeString(out.resolve("report.txt"), service.reportText());
        StringBuilder sb = new StringBuilder();
        for (EvidenceLedger.Entry e : service.ledger().entries()) sb.append(e).append('\n');
        Files.writeString(out.resolve("evidence.txt"), sb.toString());
    }

    static List<TradeEvent> load(Path file) throws IOException {
        List<TradeEvent> events = new ArrayList<>();
        for (String line : Files.readAllLines(file)) {
            if (line.isBlank() || line.startsWith("eventId")) continue;
            events.add(TradeEvent.parse(line));
        }
        return events;
    }
}
