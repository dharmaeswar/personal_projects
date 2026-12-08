import { describe, expect, it } from "vitest";
import {
  confidenceLabel,
  mayAutoApply,
  reviewSummary,
  type MappingSuggestion,
} from "./mapping";

const mk = (over: Partial<MappingSuggestion>): MappingSuggestion => ({
  source_field: "cust_id",
  target_field: "client_id",
  confidence: 0.9,
  reason: "test",
  auto_applied: true,
  needs_review: false,
  ...over,
});

describe("confidenceLabel", () => {
  it("labels >= 0.80 high, 0.50–0.79 review, below 0.50 none", () => {
    expect(confidenceLabel(0.95)).toBe("high");
    expect(confidenceLabel(0.8)).toBe("high");
    expect(confidenceLabel(0.65)).toBe("review");
    expect(confidenceLabel(0.5)).toBe("review");
    expect(confidenceLabel(0.2)).toBe("none");
  });
});

describe("mayAutoApply", () => {
  it("allows high-confidence non-PII mappings", () => {
    expect(mayAutoApply(mk({}), new Set())).toBe(true);
  });

  it("never auto-applies PII targets", () => {
    expect(mayAutoApply(mk({ target_field: "email", confidence: 0.99 }), new Set(["email"]))).toBe(false);
  });

  it("blocks low-confidence and unmapped fields", () => {
    expect(mayAutoApply(mk({ confidence: 0.6 }), new Set())).toBe(false);
    expect(mayAutoApply(mk({ target_field: null }), new Set())).toBe(false);
  });
});

describe("reviewSummary", () => {
  it("counts auto, review and unmapped suggestions", () => {
    const suggestions = [
      mk({ source_field: "a", auto_applied: true }),
      mk({ source_field: "b", auto_applied: false, needs_review: true }),
      mk({ source_field: "c", target_field: null, auto_applied: false, needs_review: true }),
    ];
    expect(reviewSummary(suggestions)).toEqual({ auto: 1, review: 1, unmapped: 1 });
  });
});
