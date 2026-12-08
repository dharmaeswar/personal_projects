// Agent and AI application engineering for the AI Developer Review Toolkit.
//
// The JD skill this implements is "Agent and AI Application Engineering":
// build AI-enabled applications with agents, tool integrations, workflows,
// memory, and human-approval mechanisms. The runner here is deterministic:
// tools are plain functions registered with the scopes they need, steps run
// in order, and any consequential step waits for a human approval before it
// runs. Nothing here calls a model or the network — the workflow, the tools
// and the memory are the application surface an LLM agent would drive.
export interface AgentTool {
  name: string;
  /** Scopes the caller must hold for this tool to run. */
  scopes: string[];
  handler: (input: unknown) => unknown;
}

export interface WorkflowStep {
  id: string;
  tool: string;
  input: unknown;
  /** Consequential steps (writes, deploys, sends) need a human approval. */
  consequential: boolean;
}

export type StepStatus = "executed" | "skipped" | "blocked";

export interface StepTrace {
  stepId: string;
  tool: string;
  status: StepStatus;
  reason: string;
  output?: unknown;
}

export interface WorkflowResult {
  traces: StepTrace[];
  executed: number;
  skipped: number;
  blocked: number;
  memory: Record<string, unknown>;
}

/** Bounded session memory: oldest entries drop first, newest turns survive. */
export class AgentMemory {
  private entries: { key: string; value: unknown }[] = [];
  private capacity: number;

  constructor(capacity = 20) {
    this.capacity = capacity;
  }

  remember(key: string, value: unknown): void {
    this.entries = this.entries.filter((e) => e.key !== key);
    this.entries.push({ key, value });
    while (this.entries.length > this.capacity) this.entries.shift();
  }

  recall(key: string): unknown {
    return this.entries.find((e) => e.key === key)?.value;
  }

  snapshot(): Record<string, unknown> {
    return Object.fromEntries(this.entries.map((e) => [e.key, e.value]));
  }
}

export interface WorkflowOptions {
  /** Scopes the agent holds for this run. */
  callerScopes?: string[];
  /** Step ids a human has approved for this run. */
  approvals?: Set<string>;
  /** Shared session memory; a fresh one is created when omitted. */
  memory?: AgentMemory;
}

/**
 * Run workflow steps through registered tools.
 * A step is blocked when its tool is unknown or the caller lacks a scope;
 * a consequential step without a human approval is skipped, never executed.
 * Each executed step's output is remembered under its step id.
 */
export function runAgentWorkflow(
  steps: WorkflowStep[],
  tools: AgentTool[],
  opts: WorkflowOptions = {},
): WorkflowResult {
  const scopes = new Set(opts.callerScopes ?? []);
  const approvals = opts.approvals ?? new Set<string>();
  const memory = opts.memory ?? new AgentMemory();
  const traces: StepTrace[] = [];

  for (const step of steps) {
    const tool = tools.find((t) => t.name === step.tool);
    if (!tool) {
      traces.push({ stepId: step.id, tool: step.tool, status: "blocked", reason: `Unknown tool: ${step.tool}` });
      continue;
    }
    const missing = tool.scopes.filter((s) => !scopes.has(s));
    if (missing.length > 0) {
      traces.push({ stepId: step.id, tool: step.tool, status: "blocked", reason: `Missing scope(s): ${missing.join(", ")}` });
      continue;
    }
    if (step.consequential && !approvals.has(step.id)) {
      traces.push({ stepId: step.id, tool: step.tool, status: "skipped", reason: "Consequential step awaiting human approval" });
      continue;
    }
    let output: unknown;
    try {
      output = tool.handler(step.input);
    } catch (err) {
      traces.push({
        stepId: step.id,
        tool: step.tool,
        status: "blocked",
        reason: `Tool failed: ${err instanceof Error ? err.message : String(err)}`,
      });
      continue;
    }
    memory.remember(step.id, output);
    traces.push({ stepId: step.id, tool: step.tool, status: "executed", reason: "Ran with required scopes", output });
  }

  return {
    traces,
    executed: traces.filter((t) => t.status === "executed").length,
    skipped: traces.filter((t) => t.status === "skipped").length,
    blocked: traces.filter((t) => t.status === "blocked").length,
    memory: memory.snapshot(),
  };
}
