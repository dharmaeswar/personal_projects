// Customer-facing dispute status, declarative React component.
// Consumes the view model from venmo/disputes.py customer_status()
// (GET /v1/disputes/{id}). Standalone component: this project ships no
// bundled frontend app, so it is rendered by whatever host app embeds it.
import React from "react";

export default function DisputeStatus({ dispute, onAddEvidence }) {
  if (!dispute) return <p role="status">Loading your dispute…</p>;
  return (
    <section aria-label="Dispute status">
      <h2>{dispute.headline}</h2>
      <p>{dispute.next_step}</p>
      <dl>
        <dt>Amount</dt>
        <dd>${dispute.amount}</dd>
        <dt>Reason</dt>
        <dd>{dispute.reason.replaceAll("_", " ")}</dd>
        <dt>Evidence submitted</dt>
        <dd>{dispute.evidence_count}</dd>
      </dl>
      <ol>
        {dispute.timeline.map((step, i) => (
          <li key={i}>
            {step.event.replaceAll(".", " ")} —{" "}
            {new Date(step.at).toLocaleString()}
          </li>
        ))}
      </ol>
      {dispute.can_add_evidence && (
        <button type="button" onClick={onAddEvidence}>
          Add evidence
        </button>
      )}
    </section>
  );
}
