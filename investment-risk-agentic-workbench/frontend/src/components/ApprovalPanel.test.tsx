import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ApprovalPanel from "./ApprovalPanel";
import type { Approval } from "../lib/api";

const PENDING: Approval = {
  id: "APR-0001",
  status: "PENDING",
  decided_by: null,
  proposal: {
    ticker: "NGR",
    name: "Northgate Rail",
    current_weight_pct: 4.8,
    target_weight_pct: 4.0,
    drift_pp: 0.8,
    estimated_trade_usd: 388800,
    needs_approval: true,
    approval_id: "APR-0001",
  },
};

describe("ApprovalPanel", () => {
  it("renders a pending rebalance with approve and reject buttons", () => {
    render(<ApprovalPanel approvals={[PENDING]} onDecide={vi.fn()} />);
    expect(screen.getByText(/Rebalance NGR/)).toBeInTheDocument();
    expect(screen.getByText(/Northgate Rail/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("calls onDecide with approve when Approve is clicked", async () => {
    const user = userEvent.setup();
    const onDecide = vi.fn();
    render(<ApprovalPanel approvals={[PENDING]} onDecide={onDecide} />);
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(onDecide).toHaveBeenCalledWith("APR-0001", "approve");
  });

  it("shows an empty state when nothing is pending", () => {
    render(<ApprovalPanel approvals={[]} onDecide={vi.fn()} />);
    expect(screen.getByText("No trades waiting for approval.")).toBeInTheDocument();
  });
});
