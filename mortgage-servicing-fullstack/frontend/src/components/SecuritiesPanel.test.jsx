import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SecuritiesPanel from './SecuritiesPanel';

const summary = {
  holdingCount: 2,
  totalMarketValue: 3500.0,
  countsByAssetClass: { EQUITY: 2, FIXED_INCOME: 0, CASH: 0, FUND: 0 },
  valueByAssetClass: { EQUITY: 3500.0, FIXED_INCOME: 0, CASH: 0, FUND: 0 },
};

const settlements = [
  { id: 's1', holdingId: 'h1', quantity: 40, settlementDate: '2026-12-10', status: 'PENDING', failureReason: null },
  { id: 's2', holdingId: 'h1', quantity: 10, settlementDate: '2026-12-09', status: 'SETTLED', failureReason: null },
];

describe('SecuritiesPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows holdings, market value and pending settlements', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => summary })
      .mockResolvedValueOnce({ ok: true, json: async () => settlements }));
    render(<SecuritiesPanel />);
    await waitFor(() => {
      expect(screen.getByText(/2 holding\(s\), \$3500 in market value, 1 settlement\(s\) pending/))
        .toBeInTheDocument();
    });
    expect(screen.getByText('Equity')).toBeInTheDocument();
    expect(screen.getByText('Fixed income')).toBeInTheDocument();
  });

  it('shows an empty state when there are no custody holdings', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ...summary, holdingCount: 0, totalMarketValue: 0 }),
      })
      .mockResolvedValueOnce({ ok: true, json: async () => [] }));
    render(<SecuritiesPanel />);
    await waitFor(() => {
      expect(screen.getByText(/No custody holdings yet/)).toBeInTheDocument();
    });
  });
});
