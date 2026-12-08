// Context engineering for the AI Developer Review Toolkit.
//
// The JD skill this implements is "context engineering systems": prompt
// management, context retrieval, knowledge packaging, and evaluation.
// Everything here is deterministic and local: prompts are versioned
// templates, retrieval ranks local text snippets by keyword overlap,
// knowledge packs are budgeted by an explicit character budget, and
// evaluation scores a caller-supplied candidate function against cases
// with expected / forbidden substrings. No live model call happens here;
// the caller supplies the candidate output (from Claude Code, Copilot,
// Cursor, or any model) and this module judges it.

export interface PromptVersion {
  name: string;
  version: number;
  template: string;
  /** Short note on what changed in this version, e.g. "added anti-invention rule". */
  changeNote: string;
  createdAt: string;
}

/** Versioned prompt registry: prompt management with pinning, not latest-only. */
export class PromptRegistry {
  private versions = new Map<string, PromptVersion[]>();
  private pinned = new Map<string, number>();

  /** Register a new version of a named prompt template. Versions start at 1 and increase. */
  register(name: string, template: string, changeNote: string): PromptVersion {
    const existing = this.versions.get(name) ?? [];
    const version: PromptVersion = {
      name,
      version: existing.length + 1,
      template,
      changeNote,
      createdAt: new Date().toISOString(),
    };
    existing.push(version);
    this.versions.set(name, existing);
    return version;
  }

  /** Latest version of a prompt, or undefined when the name was never registered. */
  latest(name: string): PromptVersion | undefined {
    const list = this.versions.get(name);
    return list === undefined ? undefined : list[list.length - 1];
  }

  /** Pin a prompt to a specific version so a workflow keeps using it after newer versions land. */
  pin(name: string, version: number): boolean {
    const list = this.versions.get(name);
    if (list === undefined || !list.some((v) => v.version === version)) return false;
    this.pinned.set(name, version);
    return true;
  }

  /** The pinned version when one exists, otherwise the latest. */
  active(name: string): PromptVersion | undefined {
    const pinned = this.pinned.get(name);
    if (pinned !== undefined) {
      return this.versions.get(name)?.find((v) => v.version === pinned);
    }
    return this.latest(name);
  }

  /** All versions of a prompt, oldest first. */
  history(name: string): PromptVersion[] {
    return [...(this.versions.get(name) ?? [])];
  }

  /** Render the active version by replacing `{placeholder}` tokens. Unknown tokens are left as-is. */
  render(name: string, values: Record<string, string>): string | undefined {
    const version = this.active(name);
    if (version === undefined) return undefined;
    return version.template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key: string) =>
      key in values ? values[key] : match,
    );
  }
}

export interface ContextSource {
  id: string;
  title: string;
  text: string;
}

export interface RetrievedContext {
  source: ContextSource;
  /** Keyword-overlap score: matched query terms / total query terms, 0–1. */
  score: number;
  matchedTerms: string[];
}

function queryTerms(query: string): string[] {
  return [...new Set(query.toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length > 2))];
}

/** Rank local sources against a query by keyword overlap. No embeddings, no network. */
export function retrieveContext(query: string, sources: ContextSource[]): RetrievedContext[] {
  const terms = queryTerms(query);
  if (terms.length === 0) return [];
  const scored: RetrievedContext[] = [];
  for (const source of sources) {
    const haystack = `${source.title} ${source.text}`.toLowerCase();
    const matched = terms.filter((t) => haystack.includes(t));
    if (matched.length > 0) {
      scored.push({ source, score: matched.length / terms.length, matchedTerms: matched });
    }
  }
  scored.sort((a, b) => b.score - a.score || a.source.id.localeCompare(b.source.id));
  return scored;
}

export interface KnowledgePack {
  /** Sources that fit inside the budget, best score first. */
  included: RetrievedContext[];
  /** Sources that scored above zero but did not fit the budget. */
  dropped: RetrievedContext[];
  /** Characters used by the included sources, against the budget. */
  usedChars: number;
  budgetChars: number;
}

/**
 * Package retrieved context into a budget: include sources best-first
 * until the character budget is spent, and report exactly what was
 * dropped so the caller can see what the model never saw.
 */
export function packageKnowledge(
  retrieved: RetrievedContext[],
  budgetChars: number,
): KnowledgePack {
  const included: RetrievedContext[] = [];
  const dropped: RetrievedContext[] = [];
  let usedChars = 0;
  for (const item of retrieved) {
    const cost = item.source.text.length;
    if (usedChars + cost <= budgetChars) {
      included.push(item);
      usedChars += cost;
    } else {
      dropped.push(item);
    }
  }
  return { included, dropped, usedChars, budgetChars };
}

export interface EvalCase {
  id: string;
  input: string;
  /** Substrings the candidate output must contain. */
  expect: string[];
  /** Substrings the candidate output must not contain. */
  forbid?: string[];
}

export interface EvalCaseResult {
  caseId: string;
  passed: boolean;
  missing: string[];
  forbiddenFound: string[];
}

export interface EvalResult {
  results: EvalCaseResult[];
  passed: number;
  failed: number;
  passRate: number;
}

/**
 * Evaluate a candidate-output function against cases. The caller supplies
 * the function that produces output for an input (a model call, a cached
 * response, or a stub in tests); this module only judges the output.
 */
export function evaluatePrompt(
  cases: EvalCase[],
  candidate: (input: string) => string,
): EvalResult {
  const results: EvalCaseResult[] = cases.map((c) => {
    const output = candidate(c.input);
    const missing = c.expect.filter((e) => !output.includes(e));
    const forbiddenFound = (c.forbid ?? []).filter((f) => output.includes(f));
    return { caseId: c.id, passed: missing.length === 0 && forbiddenFound.length === 0, missing, forbiddenFound };
  });
  const passed = results.filter((r) => r.passed).length;
  return { results, passed, failed: results.length - passed, passRate: results.length === 0 ? 1 : passed / results.length };
}
