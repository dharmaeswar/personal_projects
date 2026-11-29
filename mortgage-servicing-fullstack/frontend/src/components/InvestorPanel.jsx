import { useEffect, useState } from 'react';

// Investor marketplace: the serviced loan book sliced into rate-band pools
// (prime / near-prime / high-yield) with the figures a consultant or investor
// needs to judge a pool, plus a recorded HOLD / WATCH / DIVEST decision with
// its rationale. Served by GET /api/investor/pools and /api/investor/decisions;
// decisions are recorded with POST /api/investor/pools/{poolId}/decisions.
export default function InvestorPanel() {
  const [pools, setPools] = useState(null);
  const [decisions, setDecisions] = useState([]);
  const [loadError, setLoadError] = useState('');
  const [selectedPoolId, setSelectedPoolId] = useState('');
  const [action, setAction] = useState('HOLD');
  const [rationale, setRationale] = useState('');
  const [consultant, setConsultant] = useState('');
  const [submitError, setSubmitError] = useState('');

  const loadDecisions = () =>
    fetch('/api/investor/decisions')
      .then((response) => {
        if (!response.ok) throw new Error(`Decisions request failed: ${response.status}`);
        return response.json();
      })
      .then(setDecisions);

  useEffect(() => {
    fetch('/api/investor/pools')
      .then((response) => {
        if (!response.ok) throw new Error(`Pools request failed: ${response.status}`);
        return response.json();
      })
      .then((data) => {
        setPools(data);
        if (data.length > 0) setSelectedPoolId(data[0].id);
      })
      .catch((err) => setLoadError(err.message));
    loadDecisions().catch((err) => setLoadError(err.message));
  }, []);

  const submitDecision = (event) => {
    event.preventDefault();
    if (!rationale.trim() || !consultant.trim()) {
      setSubmitError('Rationale and consultant are both required.');
      return;
    }
    setSubmitError('');
    fetch(`/api/investor/pools/${selectedPoolId}/decisions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, rationale, consultant }),
    })
      .then((response) => {
        if (!response.ok) throw new Error(`Decision request failed: ${response.status}`);
        return response.json();
      })
      .then(() => {
        setRationale('');
        return loadDecisions();
      })
      .catch((err) => setSubmitError(err.message));
  };

  if (loadError) {
    return <p role="alert">Could not load the investor pools: {loadError}</p>;
  }
  if (!pools) {
    return <p>Loading investor pools…</p>;
  }
  if (pools.length === 0) {
    return <p>No investor pools yet.</p>;
  }

  return (
    <section>
      <h2>Investor marketplace</h2>
      <p>{pools.length} pool(s) in the serviced loan book.</p>
      <table>
        <thead>
          <tr>
            <th>Pool</th>
            <th>Loans</th>
            <th>Total principal</th>
            <th>Weighted avg rate</th>
            <th>Delinquency</th>
          </tr>
        </thead>
        <tbody>
          {pools.map((pool) => (
            <tr key={pool.id}>
              <td>{pool.name}</td>
              <td>{pool.loanCount}</td>
              <td>${pool.totalPrincipal.toLocaleString('en-US')}</td>
              <td>{pool.weightedAvgRatePct.toFixed(2)}%</td>
              <td>{pool.delinquencyRatePct.toFixed(1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>

      <form onSubmit={submitDecision}>
        <label>
          Pool
          <select value={selectedPoolId} onChange={(e) => setSelectedPoolId(e.target.value)}>
            {pools.map((pool) => (
              <option key={pool.id} value={pool.id}>{pool.name}</option>
            ))}
          </select>
        </label>
        <label>
          Decision
          <select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="HOLD">Hold</option>
            <option value="WATCH">Watch</option>
            <option value="DIVEST">Divest</option>
          </select>
        </label>
        <label>
          Rationale
          <input
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            placeholder="Why this call?"
          />
        </label>
        <label>
          Consultant
          <input
            value={consultant}
            onChange={(e) => setConsultant(e.target.value)}
            placeholder="Your name"
          />
        </label>
        <button type="submit">Record decision</button>
      </form>
      {submitError && <p role="alert">{submitError}</p>}

      <h3>Recorded decisions</h3>
      {decisions.length === 0 ? (
        <p>No decisions recorded yet.</p>
      ) : (
        <ul>
          {decisions.map((decision) => (
            <li key={decision.id}>
              {decision.action} on {decision.poolId} — {decision.rationale} ({decision.consultant})
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
