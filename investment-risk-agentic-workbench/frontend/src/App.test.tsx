import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import App from "./App";

describe("App", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => ({ approvals: [] }),
      })) as unknown as typeof fetch,
    );
  });

  it("renders the workbench title, chat panel and approval screen", async () => {
    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Investment Risk Agentic Workbench" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Ask the agent" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Agent activity trace" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Approvals — human review" }),
    ).toBeInTheDocument();
    expect(screen.getByText("No answer yet. Ask a question above.")).toBeInTheDocument();
  });
});
