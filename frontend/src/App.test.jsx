import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App.jsx'

const members = [
  { id: 'MBR-0001', name: 'Alex Rivera', age: 58, plan: 'Medicare Advantage', risk_score: 74, conditions: [], enrolled_on: '2024-02-11' },
  { id: 'MBR-0002', name: 'Priya Nair', age: 41, plan: 'PPO', risk_score: 32, conditions: [], enrolled_on: '2024-05-03' },
]
const risk = {
  total_members: 2,
  overall_average_risk_score: 53.0,
  bands: {
    low: { count: 1, average_risk_score: 32.0 },
    moderate: { count: 0, average_risk_score: null },
    high: { count: 1, average_risk_score: 74.0 },
  },
}
const throughputData = {
  days: 7, as_of: '2026-12-02', total_completed: 3, daily_average: 0.43,
  series: [{ day: '2026-12-02', completed: 3 }],
}
const overdueData = { as_of: '2026-12-02', count: 1, tasks: [] }

function mockFetch(routes) {
  global.fetch = vi.fn(async (url) => {
    const body = routes[url]
    if (body === undefined) {
      return { ok: false, status: 404, json: async () => ({ error: 'not found' }) }
    }
    return { ok: true, status: 200, json: async () => body }
  })
}

beforeEach(() => {
  mockFetch({
    '/v1/members': members,
    '/v1/analytics/member-risk': risk,
    '/v1/analytics/throughput?days=7': throughputData,
    '/v1/analytics/overdue': overdueData,
    '/v1/members/MBR-0001/care-tasks': [],
    '/v1/members/MBR-0001/appointments': [],
  })
})

describe('App', () => {
  it('renders members, risk bands, and operations stats', async () => {
    render(<App />)
    expect(await screen.findByText(/Alex Rivera — Medicare Advantage — risk 74/)).toBeInTheDocument()
    expect(await screen.findByText(/2 members, average risk score 53/)).toBeInTheDocument()
    expect(await screen.findByText(/3 tasks completed in the last 7 days/)).toBeInTheDocument()
    expect(await screen.findByText(/1 overdue tasks as of 2026-12-02/)).toBeInTheDocument()
  })

  it('shows the risk band table', async () => {
    render(<App />)
    expect(await screen.findByText('low')).toBeInTheDocument()
    expect(await screen.findByText('high')).toBeInTheDocument()
  })

  it('opens a member task board on click', async () => {
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByText(/Alex Rivera — Medicare Advantage — risk 74/))
    expect(await screen.findByText('No care tasks yet.')).toBeInTheDocument()
    expect(await screen.findByText('No appointments scheduled.')).toBeInTheDocument()
  })

  it('shows an error when the API fails', async () => {
    global.fetch = vi.fn(async () => ({
      ok: false, status: 500, json: async () => ({ error: 'server down' }),
    }))
    render(<App />)
    expect(await screen.findByText('server down')).toBeInTheDocument()
  })
})

describe('TaskBoard', () => {
  it('creates a task and lists it', async () => {
    const user = userEvent.setup()
    const created = {
      id: 'TSK-0001', member_id: 'MBR-0001', task_type: 'medication-review',
      status: 'open', due_date: '2026-12-10', created_at: '2026-12-02T00:00:00Z', notes: '',
    }
    global.fetch = vi.fn(async (url, options) => {
      if (url === '/v1/members/MBR-0001/care-tasks' && options?.method === 'POST') {
        return { ok: true, status: 201, json: async () => created }
      }
      const routes = {
        '/v1/members': members,
        '/v1/analytics/member-risk': risk,
        '/v1/analytics/throughput?days=7': throughputData,
        '/v1/analytics/overdue': overdueData,
        '/v1/members/MBR-0001/care-tasks': [],
        '/v1/members/MBR-0001/appointments': [],
      }
      return { ok: true, status: 200, json: async () => routes[url] }
    })
    render(<App />)
    await user.click(await screen.findByText(/Alex Rivera — Medicare Advantage — risk 74/))
    await user.selectOptions(screen.getByLabelText(/Task type/), 'medication-review')
    await user.type(screen.getByLabelText(/Due date/), '2026-12-10')
    await user.click(screen.getByText('Add task'))
    await waitFor(() =>
      expect(screen.getByText(/medication-review — due 2026-12-10 — open/)).toBeInTheDocument(),
    )
  })
})
