import type { TraceStep } from "../lib/api";

/** Agent activity trace: plan, retrieval, tool calls, validation. */
export default function TracePanel({ trace }: { trace: TraceStep[] }) {
  return (
    <section aria-label="Agent activity trace">
      <h2>Agent activity trace</h2>
      {trace.length === 0 ? (
        <p>No run yet. The trace appears here after the agent answers.</p>
      ) : (
        <ol>
          {trace.map((step) => (
            <li key={step.step}>
              <strong>{step.step}</strong> — {step.status}
              {step.detail ? ` — ${step.detail}` : ""}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
