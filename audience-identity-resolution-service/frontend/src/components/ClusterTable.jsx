/** Every resolved identity cluster, most events first. */
export default function ClusterTable({ clusters }) {
  if (!clusters.length) {
    return (
      <section aria-label="Clusters">
        <h2>Clusters</h2>
        <p>No identities yet — ingest events first.</p>
      </section>
    )
  }
  return (
    <section aria-label="Clusters">
      <h2>Clusters ({clusters.length})</h2>
      <table>
        <thead>
          <tr>
            <th>Cluster</th>
            <th>Events</th>
            <th>Channels</th>
            <th>Identifier types</th>
            <th>Last seen</th>
          </tr>
        </thead>
        <tbody>
          {clusters.map((cluster) => (
            <tr key={cluster.cluster_id}>
              <td>{cluster.cluster_id}</td>
              <td>{cluster.event_count}</td>
              <td>{cluster.channels.join(', ')}</td>
              <td>{cluster.identifier_types.join(', ')}</td>
              <td>{cluster.last_seen}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
