import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SecurityPanel from './SecurityPanel';

const summary = {
  totalEvents: 2,
  unacknowledged: 1,
  countsBySeverity: { LOW: 1, MEDIUM: 0, HIGH: 1, CRITICAL: 0 },
  countsByType: { LOGIN_FAILURE: 1, SUSPICIOUS_ACTIVITY: 1 },
};

const events = [
  {
    id: 'evt-1',
    type: 'SUSPICIOUS_ACTIVITY',
    severity: 'HIGH',
    source: 'waf',
    detail: 'burst from one address',
    acknowledged: false,
  },
  {
    id: 'evt-2',
    type: 'LOGIN_FAILURE',
    severity: 'LOW',
    source: 'auth-service',
    detail: 'one failure',
    acknowledged: true,
  },
];

function mockFetch() {
  vi.stubGlobal(
    'fetch',
    vi.fn((url) => {
      if (url === '/api/security/events/summary') {
        return Promise.resolve({ ok: true, json: async () => summary });
      }
      return Promise.resolve({ ok: true, json: async () => events });
    }),
  );
}

describe('SecurityPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows severity counts and the event list', async () => {
    mockFetch();
    render(<SecurityPanel />);
    await waitFor(() => {
      expect(screen.getByText(/2 security event\(s\), 1 unacknowledged/)).toBeInTheDocument();
    });
    expect(screen.getByText('Critical')).toBeInTheDocument();
    expect(screen.getByText('SUSPICIOUS_ACTIVITY')).toBeInTheDocument();
    expect(screen.getByText('Open')).toBeInTheDocument();
    expect(screen.getByText('Acknowledged')).toBeInTheDocument();
  });

  it('shows an empty state when the feed is clear', async () => {
    mockFetch();
    vi.stubGlobal(
      'fetch',
      vi.fn((url) => {
        if (url === '/api/security/events/summary') {
          return Promise.resolve({
            ok: true,
            json: async () => ({ ...summary, totalEvents: 0, unacknowledged: 0 }),
          });
        }
        return Promise.resolve({ ok: true, json: async () => [] });
      }),
    );
    render(<SecurityPanel />);
    await waitFor(() => {
      expect(screen.getByText(/No security events recorded yet/)).toBeInTheDocument();
    });
  });

  it('shows an error when the feed request fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 500 }));
    render(<SecurityPanel />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Could not load the security event feed');
    });
  });
});
