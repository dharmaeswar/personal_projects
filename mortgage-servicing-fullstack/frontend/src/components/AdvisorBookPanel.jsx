import { useEffect, useState } from 'react';

// Advisor client book summary: clients per risk profile, total assets,
// and how many clients are due a review, served by
// GET /api/advisor/book/summary. Shows the shape of an advisor's book
// and which clients need attention next.
export default function AdvisorBookPanel() {
  const [summary, setSummary] = useState(null);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    fetch('/api/advisor/book/summary')
      .then((response) => {
        if (!response.ok) throw new Error(`Advisor book request failed: ${response.status}`);
        return response.json();
      })
      .then(setSummary)
      .catch((err) => setLoadError(err.message));
  }, []);

  if (loadError) {
    return <p role="alert">Could not load the advisor book summary: {loadError}</p>;
  }
  if (!summary) {
    return <p>Loading advisor book summary…</p>;
  }
  if (summary.totalClients === 0) {
    return <p>No advisor clients yet. Add a client to start the advisor book.</p>;
  }

  const profiles = [
    ['Conservative', summary.clientsByRiskProfile.CONSERVATIVE ?? 0],
    ['Moderate', summary.clientsByRiskProfile.MODERATE ?? 0],
    ['Aggressive', summary.clientsByRiskProfile.AGGRESSIVE ?? 0],
  ];

  return (
    <section>
      <h2>Advisor client book</h2>
      <p>
        {summary.totalClients} client(s), ${summary.totalAssets} in assets,{' '}
        {summary.clientsNeedingReview} due a review.
      </p>
      <table>
        <thead>
          <tr>
            <th>Risk profile</th>
            <th>Clients</th>
          </tr>
        </thead>
        <tbody>
          {profiles.map(([profile, count]) => (
            <tr key={profile}>
              <td>{profile}</td>
              <td>{count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
