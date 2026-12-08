interface Incident {
  incident_id: string;
  severity: string;
  title: string;
  dataset_id: string | null;
  status: string;
}

interface Props {
  incidents: Incident[];
  onRefresh: () => Promise<void>;
  onAcknowledge: (id: string) => Promise<void>;
  onResolve: (id: string) => Promise<void>;
}

export default function MonitoringDashboard({ incidents, onRefresh, onAcknowledge, onResolve }: Props) {
  return (
    <section>
      <h2>4. Monitoring &amp; incidents</h2>
      <button type="button" onClick={() => void onRefresh()}>
        Refresh incidents
      </button>
      {incidents.length === 0 ? (
        <p>No open incidents.</p>
      ) : (
        <ul>
          {incidents.map((inc) => (
            <li key={inc.incident_id}>
              <strong>{inc.incident_id}</strong> [{inc.severity}] {inc.title} — {inc.status}
              {inc.status === "open" && (
                <button type="button" onClick={() => void onAcknowledge(inc.incident_id)}>
                  Acknowledge
                </button>
              )}
              {inc.status !== "resolved" && (
                <button type="button" onClick={() => void onResolve(inc.incident_id)}>
                  Resolve
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
