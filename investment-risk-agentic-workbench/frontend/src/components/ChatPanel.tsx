import { useEffect, useState } from "react";
import type { AskResponse } from "../lib/api";

interface ChatPanelProps {
  onAsk: (question: string) => Promise<AskResponse>;
}

const SAMPLE_QUESTIONS = [
  "What is the portfolio worth and what is the largest holding?",
  "What is the interest rate risk and duration of the portfolio?",
  "Rebalance NGR back to its target weight.",
];

/** Chat interface with a streaming-style reveal of the agent's answer. */
export default function ChatPanel({ onAsk }: ChatPanelProps) {
  const [question, setQuestion] = useState("");
  const [fullAnswer, setFullAnswer] = useState("");
  const [shownAnswer, setShownAnswer] = useState("");
  const [citations, setCitations] = useState<string[]>([]);
  const [grounded, setGrounded] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Streaming display: reveal the answer a chunk at a time.
  useEffect(() => {
    if (!fullAnswer) return;
    setShownAnswer("");
    let index = 0;
    const timer = window.setInterval(() => {
      index = Math.min(fullAnswer.length, index + 12);
      setShownAnswer(fullAnswer.slice(0, index));
      if (index >= fullAnswer.length) window.clearInterval(timer);
    }, 15);
    return () => window.clearInterval(timer);
  }, [fullAnswer]);

  async function ask(q: string) {
    const trimmed = q.trim();
    if (!trimmed || loading) return;
    setLoading(true);
    setError("");
    try {
      const response = await onAsk(trimmed);
      setFullAnswer(response.answer);
      setCitations(response.citations);
      setGrounded(response.grounded);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The agent could not answer.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section aria-label="Ask the agent">
      <h2>Ask the agent</h2>
      <div className="samples">
        {SAMPLE_QUESTIONS.map((sample) => (
          <button key={sample} type="button" onClick={() => ask(sample)}>
            {sample}
          </button>
        ))}
      </div>
      <label htmlFor="question">Question about the portfolio</label>
      <textarea
        id="question"
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
        rows={3}
        placeholder="Ask about holdings, risk, duration, or a rebalance…"
      />
      <button type="button" onClick={() => ask(question)} disabled={loading}>
        {loading ? "Working…" : "Ask"}
      </button>
      {error && <p role="alert">{error}</p>}
      {shownAnswer && (
        <div className="answer">
          <p>{shownAnswer}</p>
          {grounded !== null && (
            <p>{grounded ? "Grounded in sources." : "Not grounded — check the sources."}</p>
          )}
          {citations.length > 0 && (
            <p>
              Sources: {citations.map((citation) => `[${citation}]`).join(", ")}
            </p>
          )}
        </div>
      )}
      {!shownAnswer && !loading && <p>No answer yet. Ask a question above.</p>}
    </section>
  );
}
