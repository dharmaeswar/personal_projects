import { useEffect, useState } from 'react';

// Field Rewards summary: accounts per tier plus total points outstanding
// and lifetime points, served by GET /api/rewards/summary. Shows how the
// rewards portfolio is distributed across Bronze, Silver and Gold tiers.
export default function RewardsPanel() {
  const [summary, setSummary] = useState(null);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    fetch('/api/rewards/summary')
      .then((response) => {
        if (!response.ok) throw new Error(`Rewards request failed: ${response.status}`);
        return response.json();
      })
      .then(setSummary)
      .catch((err) => setLoadError(err.message));
  }, []);

  if (loadError) {
    return <p role="alert">Could not load the field rewards summary: {loadError}</p>;
  }
  if (!summary) {
    return <p>Loading field rewards summary…</p>;
  }
  if (summary.totalAccounts === 0) {
    return <p>No reward accounts yet. Create one to start the rewards portfolio.</p>;
  }

  const tiers = [
    ['Bronze', summary.countsByTier.BRONZE ?? 0],
    ['Silver', summary.countsByTier.SILVER ?? 0],
    ['Gold', summary.countsByTier.GOLD ?? 0],
  ];

  return (
    <section>
      <h2>Field rewards</h2>
      <p>
        {summary.totalAccounts} reward account(s), {summary.totalPointsOutstanding} points
        outstanding, {summary.totalLifetimePoints} lifetime points.
      </p>
      <table>
        <thead>
          <tr>
            <th>Tier</th>
            <th>Accounts</th>
          </tr>
        </thead>
        <tbody>
          {tiers.map(([tier, count]) => (
            <tr key={tier}>
              <td>{tier}</td>
              <td>{count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
