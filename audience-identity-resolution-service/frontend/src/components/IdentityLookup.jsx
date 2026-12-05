import { useState } from 'react'
import { api } from '../lib/api.js'

const ID_TYPES = ['device_id', 'cookie_id', 'maid', 'email_hash', 'household_id']

/** Look one identifier up in the identity graph and show its cluster. */
export default function IdentityLookup() {
  const [idType, setIdType] = useState('device_id')
  const [value, setValue] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function onLookup(event) {
    event.preventDefault()
    setError('')
    setResult(null)
    if (!value.trim()) {
      setError('Enter an identifier value first.')
      return
    }
    setLoading(true)
    try {
      setResult(await api.lookup(idType, value.trim()))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <section aria-label="Identity lookup">
      <h2>Identity lookup</h2>
      <form onSubmit={onLookup}>
        <label>
          Identifier type
          <select value={idType} onChange={(e) => setIdType(e.target.value)}>
            {ID_TYPES.map((type) => (
              <option key={type} value={type}>{type}</option>
            ))}
          </select>
        </label>
        <label>
          Value
          <input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="e.g. tv-100"
          />
        </label>
        <button type="submit" disabled={loading}>
          {loading ? 'Looking up…' : 'Look up'}
        </button>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && (
        <div>
          <p>Cluster: <strong>{result.cluster_id}</strong></p>
          <p>Identifiers: {result.identifiers.join(', ')}</p>
          {result.profile && (
            <p>
              {result.profile.event_count} events · channels:{' '}
              {result.profile.channels.join(', ') || 'none'} ·{' '}
              {result.profile.first_seen} → {result.profile.last_seen}
            </p>
          )}
        </div>
      )}
    </section>
  )
}
