package com.dharmaeswar.connectors;

/**
 * Observability: turns metrics and the last error into a short health report
 * a user can read to understand, monitor, and troubleshoot a connection.
 */
public final class Diagnostics {

    public enum Status {
        OK, DEGRADED, FAILED
    }

    private Diagnostics() {
    }

    public static Status status(ConnectorMetrics metrics, String lastError) {
        if (lastError != null) {
            return Status.FAILED;
        }
        if (metrics.errors() > 0) {
            return Status.DEGRADED;
        }
        return Status.OK;
    }

    public static String report(String connectorName, ConnectorMetrics metrics,
                                String lastError, long pendingRecords) {
        Status s = status(metrics, lastError);
        StringBuilder sb = new StringBuilder();
        sb.append("connector=").append(connectorName)
                .append(" status=").append(s)
                .append(" ").append(metrics)
                .append(" pending=").append(pendingRecords);
        if (lastError != null) {
            sb.append(" lastError=").append(lastError);
        }
        if (s == Status.DEGRADED) {
            sb.append(" | hint: errors were retried and recovered; check the DLQ.");
        }
        if (s == Status.FAILED) {
            sb.append(" | hint: connector stopped on an error; fix the cause, then resume from the checkpoint.");
        }
        return sb.toString();
    }
}
