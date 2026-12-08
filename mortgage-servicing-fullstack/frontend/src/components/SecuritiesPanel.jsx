import { useEffect, useState } from 'react';

// Securities servicing: custody holdings and their settlement status,
// served by GET /api/securities/holdings/summary and
// GET /api/securities/settlements. Shows the book's total market value
// by asset class and which settlements are still pending.
export default function SecuritiesPanel() {
  const [summary, setSummary] = useState(null);
  const [settlements, setSettlements] = useState([]);
  const [loadError, setLoadError] = useState('');

  useEffect(() => {
    Promise.all([
      fetch('/api/securities/holdings/summary').then((response) => {
        if (!response.ok) {
          throw new Error(`Holdings summary request failed: ${response.status}`);
        }
        return response.json();
      }),
      fetch('/api/securities/settlements').then((response) => {
        if (!response.ok) {
          throw new Error(`Settlements request failed: ${response.status}`);
        }
        return response.json();
      }),
    ])
      .then(([summaryData, settlementData]) => {
        setSummary(summaryData);
        setSettlements(settlementData);
      })
      .catch((err) => setLoadError(err.message));
  }, []);

  if (loadError) {
    return <p role="alert">Could not load securities servicing: {loadError}</p>;
  }
  if (!summary) {
    return <p>Loading securities servicing…</p>;
  }
  if (summary.holdingCount === 0) {
    return <p>No custody holdings yet. Add a holding to start securities servicing.</p>;
  }

  const pending = settlements.filter((s) => s.status === 'PENDING').length;
  const classes = [
    ['Equity', summary.countsByAssetClass.EQUITY ?? 0],
    ['Fixed income', summary.countsByAssetClass.FIXED_INCOME ?? 0],
    ['Cash', summary.countsByAssetClass.CASH ?? 0],
    ['Fund', summary.countsByAssetClass.FUND ?? 0],
  ];

  return (
    <section>
      <h2>Securities servicing</h2>
      <p>
        {summary.holdingCount} holding(s), ${summary.totalMarketValue} in market value,{' '}
        {pending} settlement(s) pending.
      </p>
      <table>
        <thead>
          <tr>
            <th>Asset class</th>
            <th>Holdings</th>
          </tr>
        </thead>
        <tbody>
          {classes.map(([label, count]) => (
            <tr key={label}>
              <td>{label}</td>
              <td>{count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
