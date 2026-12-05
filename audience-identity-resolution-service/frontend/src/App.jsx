import { useEffect, useState } from 'react'
import { api } from './lib/api.js'
import IdentityLookup from './components/IdentityLookup.jsx'
import ClusterTable from './components/ClusterTable.jsx'
import SegmentBuilder from './components/SegmentBuilder.jsx'
import QuarantineTable from './components/QuarantineTable.jsx'
import MetricsPanel from './components/MetricsPanel.jsx'

/** Dashboard for the identity resolution service.
 *
 * Loads clusters, quarantine rows, and metrics once on mount; the
 * lookup and segment tools call the API on demand. A failed load shows
 * the error instead of an empty dashboard — an operator should see a
 * dead backend, not an empty audience.
 */
export default function App() {
  const [clusters, setClusters] = useState([])
  const [quarantined, setQuarantined] = useState([])
  const [metrics, setMetrics] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    Promise.all([api.clusters(), api.quarantine(), api.metrics()])
      .then(([clusterList, quarantineList, metricSnapshot]) => {
        if (cancelled) return
        setClusters(clusterList)
        setQuarantined(quarantineList)
        setMetrics(metricSnapshot)
      })
      .catch((err) => {
        if (!cancelled) setError(err.message)
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <main>
      <h1>Audience Identity Resolution</h1>
      <p>
        Resolve identifiers into identities, build audiences from the
        graph, and watch data quality — all data is synthetic demo data.
      </p>
      {error && <p role="alert">{error}</p>}
      <IdentityLookup />
      <ClusterTable clusters={clusters} />
      <SegmentBuilder />
      <QuarantineTable quarantined={quarantined} />
      <MetricsPanel metrics={metrics} />
    </main>
  )
}
