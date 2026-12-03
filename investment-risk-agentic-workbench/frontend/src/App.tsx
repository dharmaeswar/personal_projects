import { useCallback, useEffect, useState } from "react";
import ChatPanel from "./components/ChatPanel";
import TracePanel from "./components/TracePanel";
import ApprovalPanel from "./components/ApprovalPanel";
import {
  askQuestion,
  decideApproval,
  listApprovals,
  type Approval,
  type AskResponse,
  type TraceStep,
} from "./lib/api";

export default function App() {
  const [trace, setTrace] = useState<TraceStep[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [error, setError] = useState("");

  const refreshApprovals = useCallback(async () => {
    try {
      const data = await listApprovals();
      setApprovals(data.approvals);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load approvals.");
    }
  }, []);

  useEffect(() => {
    void refreshApprovals();
  }, [refreshApprovals]);

  async function handleAsk(question: string): Promise<AskResponse> {
    const response = await askQuestion(question);
    setTrace(response.trace);
    await refreshApprovals();
    return response;
  }

  async function handleDecide(id: string, decision: "approve" | "reject") {
    await decideApproval(id, decision);
    await refreshApprovals();
  }

  return (
    <main>
      <h1>Investment Risk Agentic Workbench</h1>
      <p>
        Ask the agent about the seeded portfolio. Answers are grounded in the
        research notes and tool results, and every proposed trade waits for a
        human to approve it.
      </p>
      {error && <p role="alert">{error}</p>}
      <ChatPanel onAsk={handleAsk} />
      <TracePanel trace={trace} />
      <ApprovalPanel approvals={approvals} onDecide={(id, d) => void handleDecide(id, d)} />
    </main>
  );
}
