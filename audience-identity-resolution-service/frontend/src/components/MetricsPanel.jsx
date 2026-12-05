/** Service counters and latency percentiles from GET /metrics. */
export default function MetricsPanel({ metrics }) {
  if (!metrics) {
    return (
      <section aria-label="Metrics">
        <h2>Metrics</h2>
        <p>Metrics unavailable.</p>
      </section>
    )
  }
  const timers = metrics.timers || {}
  return (
    <section aria-label="Metrics">
      <h2>Metrics</h2>
      <ul>
        {Object.entries(metrics.counters || {}).map(([name, value]) => (
          <li key={name}>{name}: {value}</li>
        ))}
      </ul>
      {Object.entries(timers).map(([name, timer]) => (
        <p key={name}>
          {name}: {timer.count} samples, p50 {timer.p50_ms} ms, p95 {timer.p95_ms} ms
        </p>
      ))}
    </section>
  )
}
