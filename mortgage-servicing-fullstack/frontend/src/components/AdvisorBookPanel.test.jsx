import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AdvisorBookPanel from './AdvisorBookPanel';

const summary = {
  totalClients: 3,
  totalAssets: 400000.0,
  clientsByRiskProfile: { CONSERVATIVE: 1, MODERATE: 1, AGGRESSIVE: 1 },
  clientsNeedingReview: 2,
};

describe('AdvisorBookPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows client counts, assets and reviews due', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => summary,
    }));
    render(<AdvisorBookPanel />);
    await waitFor(() => {
      expect(screen.getByText(/3 client\(s\), \$400000 in assets, 2 due a review/))
        .toBeInTheDocument();
    });
    expect(screen.getByText('Conservative')).toBeInTheDocument();
    expect(screen.getByText('Aggressive')).toBeInTheDocument();
  });

  it('shows an empty state when there are no advisor clients', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ...summary, totalClients: 0 }),
    }));
    render(<AdvisorBookPanel />);
    await waitFor(() => {
      expect(screen.getByText(/No advisor clients yet/)).toBeInTheDocument();
    });
  });

  it('shows an error when the advisor book request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    render(<AdvisorBookPanel />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Could not load the advisor book summary');
    });
  });
});
