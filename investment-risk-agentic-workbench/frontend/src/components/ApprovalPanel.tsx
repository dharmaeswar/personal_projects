import type { Approval } from "../lib/api";

interface ApprovalPanelProps {
  approvals: Approval[];
  onDecide: (id: string, decision: "approve" | "reject") => void;
}

/** Human-in-the-loop review screen: every proposed trade waits here. */
export default function ApprovalPanel({ approvals, onDecide }: ApprovalPanelProps) {
  const pending = approvals.filter((a) => a.status === "PENDING");
  return (
    <section aria-label="Approvals">
      <h2>Approvals — human review</h2>
      {pending.length === 0 ? (
        <p>No trades waiting for approval.</p>
      ) : (
        <ul>
          {pending.map((approval) => (
            <li key={approval.id}>
              <strong>
                Rebalance {approval.proposal.ticker} ({approval.proposal.name})
              </strong>
              <span>
                {" "}
                from {approval.proposal.current_weight_pct}% to{" "}
                {approval.proposal.target_weight_pct}% — about $
                {approval.proposal.estimated_trade_usd.toLocaleString()}
              </span>
              <div>
                <button
                  type="button"
                  onClick={() => onDecide(approval.id, "approve")}
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() => onDecide(approval.id, "reject")}
                >
                  Reject
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {approvals.filter((a) => a.status !== "PENDING").length > 0 && (
        <p>
          Decided:{" "}
          {approvals
            .filter((a) => a.status !== "PENDING")
            .map((a) => `${a.id} ${a.status}`)
            .join(", ")}
        </p>
      )}
    </section>
  );
}
