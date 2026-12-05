import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App.jsx'

const clusters = [
  {
    cluster_id: 'device_id:tv-100',
    identifiers: ['device_id:tv-100', 'email_hash:e-aaa', 'maid:m-100'],
    identifier_types: ['device_id', 'email_hash', 'maid'],
    event_count: 2,
    event_types: { impression: 1, click: 1 },
    channels: ['ctv', 'mobile'],
    first_seen: '2026-11-20T19:02:11Z',
    last_seen: '2026-11-21T08:15:02Z',
  },
  {
    cluster_id: 'maid:m-200',
    identifiers: ['maid:m-200'],
    identifier_types: ['maid'],
    event_count: 1,
    event_types: { impression: 1 },
    channels: ['mobile'],
    first_seen: '2026-11-20T12:00:00Z',
    last_seen: '2026-11-20T12:00:00Z',
  },
]
const quarantined = [
  {
    event: { ts: '2026-11-20T00:00:00Z', channel: 'billboard', event_type: 'impression' },
    reason: "unknown channel: 'billboard'",
  },
]
const metrics = {
  counters: { events_accepted: 3, events_quarantined: 1 },
  timers: { lookup_seconds: { count: 1, p50_ms: 0.4, p95_ms: 0.4 } },
}

function mockFetch(routes) {
  global.fetch = vi.fn(async (url, options) => {
    const key = options && options.method === 'POST' ? `POST ${url}` : url
    const body = routes[key]
    if (body === undefined) {
      return { ok: false, status: 404, json: async () => ({ error: 'not found' }) }
    }
    return { ok: true, status: 200, json: async () => body }
  })
}

beforeEach(() => {
  mockFetch({
    '/clusters': { clusters },
    '/quarantine': { quarantined },
    '/metrics': metrics,
    '/identities/device_id/tv-100': {
      cluster_id: 'device_id:tv-100',
      identifiers: ['device_id:tv-100', 'email_hash:e-aaa', 'maid:m-100'],
      profile: clusters[0],
    },
    'POST /segments/evaluate': { ctv_heavy: ['device_id:tv-100'] },
  })
})

describe('App', () => {
  it('renders clusters, quarantine, and metrics from the API', async () => {
    render(<App />)
    expect(await screen.findByText('Clusters (2)')).toBeInTheDocument()
    expect(screen.getByText('device_id:tv-100')).toBeInTheDocument()
    expect(screen.getByText('maid:m-200')).toBeInTheDocument()
    expect(screen.getByText('Quarantine (1)')).toBeInTheDocument()
    expect(screen.getByText("unknown channel: 'billboard'")).toBeInTheDocument()
    expect(screen.getByText('events_accepted: 3')).toBeInTheDocument()
  })

  it('looks an identifier up and shows its cluster', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText('Clusters (2)')
    await user.type(screen.getByPlaceholderText('e.g. tv-100'), 'tv-100')
    await user.click(screen.getByRole('button', { name: 'Look up' }))
    expect(await screen.findByText(/Cluster:/)).toBeInTheDocument()
    expect(screen.getByText('device_id:tv-100', { selector: 'strong' })).toBeInTheDocument()
  })

  it('evaluates a segment and lists matching identities', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText('Clusters (2)')
    await user.click(screen.getByRole('button', { name: 'Evaluate' }))
    await waitFor(() => {
      expect(screen.getByText(/1 identity match:/)).toBeInTheDocument()
    })
  })

  it('shows a load error instead of an empty dashboard', async () => {
    global.fetch = vi.fn(async () => ({
      ok: false,
      status: 500,
      json: async () => ({ error: 'service unavailable' }),
    }))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('service unavailable')
  })
})
