import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import RewardsPanel from './RewardsPanel';

const summary = {
  totalAccounts: 3,
  totalPointsOutstanding: 6500,
  totalLifetimePoints: 6500,
  countsByTier: { BRONZE: 1, SILVER: 1, GOLD: 1 },
};

describe('RewardsPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows tier counts and point totals', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => summary,
    }));
    render(<RewardsPanel />);
    await waitFor(() => {
      expect(screen.getByText(/3 reward account\(s\), 6500 points/)).toBeInTheDocument();
    });
    expect(screen.getByText('Bronze')).toBeInTheDocument();
    expect(screen.getByText('Gold')).toBeInTheDocument();
  });

  it('shows an empty state when there are no reward accounts', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ...summary, totalAccounts: 0 }),
    }));
    render(<RewardsPanel />);
    await waitFor(() => {
      expect(screen.getByText(/No reward accounts yet/)).toBeInTheDocument();
    });
  });

  it('shows an error when the rewards request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    render(<RewardsPanel />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Could not load the field rewards summary');
    });
  });
});
