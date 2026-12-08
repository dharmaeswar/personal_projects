/** Mapping guardrail helpers — the frontend mirror of the backend rules in
 *  selfservice/mapping.py. The backend is the source of truth; these helpers
 *  only decide what the UI shows before the server answers. */

export const AUTO_APPLY_THRESHOLD = 0.8;
export const REVIEW_THRESHOLD = 0.5;

export interface MappingSuggestion {
  source_field: string;
  target_field: string | null;
  confidence: number;
  reason: string;
  auto_applied: boolean;
  needs_review: boolean;
}

export function confidenceLabel(confidence: number): "high" | "review" | "none" {
  if (confidence >= AUTO_APPLY_THRESHOLD) return "high";
  if (confidence >= REVIEW_THRESHOLD) return "review";
  return "none";
}

/** True when the UI may show a suggestion as auto-applied. PII targets are
 *  never auto-applied, whatever the confidence. */
export function mayAutoApply(s: MappingSuggestion, piiTargets: Set<string>): boolean {
  if (s.target_field === null) return false;
  if (piiTargets.has(s.target_field)) return false;
  return s.confidence >= AUTO_APPLY_THRESHOLD;
}

export function reviewSummary(suggestions: MappingSuggestion[]): {
  auto: number;
  review: number;
  unmapped: number;
} {
  let auto = 0;
  let review = 0;
  let unmapped = 0;
  for (const s of suggestions) {
    if (s.target_field === null) unmapped += 1;
    else if (s.auto_applied) auto += 1;
    else review += 1;
  }
  return { auto, review, unmapped };
}
