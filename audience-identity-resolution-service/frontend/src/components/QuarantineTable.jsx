/** Quarantined rows with the exact reason each one failed validation. */
export default function QuarantineTable({ quarantined }) {
  return (
    <section aria-label="Quarantine">
      <h2>Quarantine ({quarantined.length})</h2>
      {!quarantined.length ? (
        <p>No quarantined rows.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Reason</th>
              <th>Channel</th>
              <th>Event type</th>
              <th>Timestamp</th>
            </tr>
          </thead>
          <tbody>
            {quarantined.map((row, index) => (
              <tr key={`${row.reason}-${index}`}>
                <td>{row.reason}</td>
                <td>{row.event.channel}</td>
                <td>{row.event.event_type}</td>
                <td>{row.event.ts}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
