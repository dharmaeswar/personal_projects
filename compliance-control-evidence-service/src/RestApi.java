package cces;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/**
 * Minimal Java REST API over the control service (JDK HttpServer, no
 * framework): POST /events with CSV rows, GET /evidence, GET /report.
 * Port 0 picks an ephemeral port; getPort() reports the bound port.
 */
public final class RestApi {
    private final ControlService service;
    private final HttpServer server;

    public RestApi(ControlService service, int port) throws IOException {
        this.service = service;
        this.server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/events", this::handleEvents);
        server.createContext("/evidence", this::handleEvidence);
        server.createContext("/report", this::handleReport);
        server.setExecutor(null);
    }

    public void start() {
        server.start();
    }

    public void stop() {
        server.stop(0);
    }

    public int port() {
        return server.getAddress().getPort();
    }

    private void handleEvents(HttpExchange ex) throws IOException {
        if (!ex.getRequestMethod().equalsIgnoreCase("POST")) {
            send(ex, 405, "method not allowed\n");
            return;
        }
        String body = new String(ex.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
        List<TradeEvent> events = new ArrayList<>();
        for (String line : body.split("\\R")) {
            if (line.isBlank() || line.startsWith("eventId")) continue;
            events.add(TradeEvent.parse(line));
        }
        service.submitAll(events);
        service.processAll();
        send(ex, 200, "accepted=" + events.size() + "\n" + service.reportText());
    }

    private void handleEvidence(HttpExchange ex) throws IOException {
        StringBuilder sb = new StringBuilder();
        for (EvidenceLedger.Entry e : service.ledger().entries()) sb.append(e).append('\n');
        send(ex, 200, sb.toString());
    }

    private void handleReport(HttpExchange ex) throws IOException {
        send(ex, 200, service.reportText());
    }

    private static void send(HttpExchange ex, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        ex.getResponseHeaders().set("Content-Type", "text/plain; charset=utf-8");
        ex.sendResponseHeaders(status, bytes.length);
        try (OutputStream os = ex.getResponseBody()) {
            os.write(bytes);
        }
    }
}
