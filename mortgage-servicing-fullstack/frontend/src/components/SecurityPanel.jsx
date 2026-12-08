import { useEffect, useState } from 'react';

// Security event feed: severity counts from GET /api/security/events/summary
// plus the newest-first event list from GET /api/security/events. This is the
// triage view for the Global Security feed — which event types are firing,
// how many are still unacknowledged, and what each event says.
export default function SecurityPanel() {
  const [summary, setSummary] = useState(null);
  const [events, setEvents] = useState(null);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    Promise.all([
      fetch('/api/security/events/summary').then((response) => {
        if (!response.ok) throw new Error(`Security summary request failed: ${response.status}`);
        return response.json();
      }),
      fetch('/api/security/events').then((response) => {
        if (!response.ok) throw new Error(`Security events request failed: ${response.status}`);
        return response.json();
      }),
    ])
      .then(([summaryData, eventsData]) => {
        setSummary(summaryData);
        setEvents(eventsData);
      })
      .catch((err) => setLoadError(err.message));
  }, []);

  if (loadError) {
    return <p role="alert">Could not load the security event feed: {loadError}</p>;
  }
  if (!summary || !events) {
    return <p>Loading security event feed…</p>;
  }
  if (summary.totalEvents === 0) {
    return <p>No security events recorded yet. The feed is clear.</p>;
  }

  const severities = [
    ['Low', summary.countsBySeverity.LOW ?? 0],
    ['Medium', summary.countsBySeverity.MEDIUM ?? 0],
    ['High', summary.countsBySeverity.HIGH ?? 0],
    ['Critical', summary.countsBySeverity.CRITICAL ?? 0],
  ];

  return (
    <section>
      <h2>Security events</h2>
      <p>
        {summary.totalEvents} security event(s), {summary.unacknowledged} unacknowledged.
      </p>
      <table>
        <thead>
          <tr>
            <th>Severity</th>
            <th>Events</th>
          </tr>
        </thead>
        <tbody>
          {severities.map(([severity, count]) => (
            <tr key={severity}>
              <td>{severity}</td>
              <td>{count}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <table>
        <thead>
          <tr>
            <th>Type</th>
            <th>Severity</th>
            <th>Source</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {events.map((event) => (
            <tr key={event.id}>
              <td>{event.type}</td>
              <td>{event.severity}</td>
              <td>{event.source}</td>
              <td>{event.acknowledged ? 'Acknowledged' : 'Open'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
