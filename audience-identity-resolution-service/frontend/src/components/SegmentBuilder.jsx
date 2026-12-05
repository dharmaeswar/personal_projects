import { useState } from 'react'
import { api } from '../lib/api.js'

const PRESETS = {
  ctv_heavy: {
    all: [
      { field: 'channels', op: 'contains', value: 'ctv' },
      { field: 'event_count', op: '>=', value: 3 },
    ],
  },
  cross_device: {
    all: [{ field: 'identifier_types', op: 'contains', value: 'maid' }],
  },
}

/** Evaluate a named segment rule and list the matching cluster IDs. */
export default function SegmentBuilder() {
  const [name, setName] = useState('ctv_heavy')
  const [matches, setMatches] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function onEvaluate(event) {
    event.preventDefault()
    setError('')
    setMatches(null)
    setLoading(true)
    try {
      const result = await api.evaluateSegments({ [name]: PRESETS[name] })
      setMatches(result[name] || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <section aria-label="Segments">
      <h2>Segments</h2>
      <form onSubmit={onEvaluate}>
        <label>
          Segment
          <select value={name} onChange={(e) => setName(e.target.value)}>
            {Object.keys(PRESETS).map((preset) => (
              <option key={preset} value={preset}>{preset}</option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={loading}>
          {loading ? 'Evaluating…' : 'Evaluate'}
        </button>
      </form>
      <p>
        Rule: {JSON.stringify(PRESETS[name])}
      </p>
      {error && <p role="alert">{error}</p>}
      {matches !== null && (
        <p>
          {matches.length} {matches.length === 1 ? 'identity' : 'identities'} match:{' '}
          {matches.length ? matches.join(', ') : 'none'}
        </p>
      )}
    </section>
  )
}
