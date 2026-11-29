import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import InvestorPanel from './InvestorPanel';

const pools = [
  {
    id: 'prime', name: 'Prime', loanCount: 2, totalPrincipal: 400000,
    weightedAvgRatePct: 4.6, delinquentCount: 0, delinquencyRatePct: 0.0,
    avgTermMonths: 360.0,
  },
  {
    id: 'near-prime', name: 'Near-prime', loanCount: 1, totalPrincipal: 150000,
    weightedAvgRatePct: 6.0, delinquentCount: 1, delinquencyRatePct: 100.0,
    avgTermMonths: 360.0,
  },
  {
    id: 'high-yield', name: 'High-yield', loanCount: 0, totalPrincipal: 0,
    weightedAvgRatePct: 0, delinquentCount: 0, delinquencyRatePct: 0.0,
    avgTermMonths: 0.0,
  },
];

function mockFetch({ decisions = [], postDecision = null } = {}) {
  const calls = [];
  vi.stubGlobal('fetch', vi.fn((url, options) => {
    calls.push(url);
    if (url === '/api/investor/pools') {
      return Promise.resolve({ ok: true, json: async () => pools });
    }
    if (url === '/api/investor/decisions') {
      return Promise.resolve({ ok: true, json: async () => decisions });
    }
    if (url.startsWith('/api/investor/pools/') && options?.method === 'POST') {
      return Promise.resolve({ ok: true, json: async () => postDecision });
    }
    return Promise.resolve({ ok: false, status: 404 });
  }));
  return calls;
}

describe('InvestorPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows pool figures and delinquency rates', async () => {
    mockFetch();
    render(<InvestorPanel />);
    await waitFor(() => {
      expect(screen.getByRole('cell', { name: 'Prime' })).toBeInTheDocument();
    });
    expect(screen.getByText('$400,000')).toBeInTheDocument();
    expect(screen.getByText('4.60%')).toBeInTheDocument();
    expect(screen.getByText('100.0%')).toBeInTheDocument();
    expect(screen.getByText('3 pool(s) in the serviced loan book.')).toBeInTheDocument();
  });

  it('records a decision and shows it in the list', async () => {
    const user = userEvent.setup();
    const created = {
      id: 'dec-1', poolId: 'prime', action: 'DIVEST',
      rationale: 'Delinquency rising in this band.', consultant: 'A. Consultant',
      decidedAt: '2026-11-29T10:00:00',
    };
    let decisions = [];
    vi.stubGlobal('fetch', vi.fn((url, options) => {
      if (url === '/api/investor/pools') {
        return Promise.resolve({ ok: true, json: async () => pools });
      }
      if (url === '/api/investor/decisions') {
        return Promise.resolve({ ok: true, json: async () => decisions });
      }
      if (url.startsWith('/api/investor/pools/') && options?.method === 'POST') {
        decisions = [created];
        return Promise.resolve({ ok: true, json: async () => created });
      }
      return Promise.resolve({ ok: false, status: 404 });
    }));
    render(<InvestorPanel />);
    await waitFor(() => {
      expect(screen.getByRole('cell', { name: 'Prime' })).toBeInTheDocument();
    });
    await user.selectOptions(screen.getByLabelText('Decision'), 'DIVEST');
    await user.type(screen.getByLabelText('Rationale'), 'Delinquency rising in this band.');
    await user.type(screen.getByLabelText('Consultant'), 'A. Consultant');
    await user.click(screen.getByRole('button', { name: 'Record decision' }));
    await waitFor(() => {
      expect(screen.getByText(/DIVEST on prime/)).toBeInTheDocument();
    });
    expect(screen.getByText(/A\. Consultant/)).toBeInTheDocument();
  });

  it('requires rationale and consultant before submitting', async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch();
    render(<InvestorPanel />);
    await waitFor(() => {
      expect(screen.getByRole('cell', { name: 'Prime' })).toBeInTheDocument();
    });
    await user.click(screen.getByRole('button', { name: 'Record decision' }));
    expect(await screen.findByRole('alert'))
      .toHaveTextContent('Rationale and consultant are both required.');
    expect(fetchMock.filter((url) => url.includes('/decisions')).length).toBe(1);
  });

  it('shows an error when the pools request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    render(<InvestorPanel />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Could not load the investor pools');
    });
  });
});
