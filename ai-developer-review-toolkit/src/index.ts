// Public API of the AI Developer Review Toolkit.
export { parseDiff, isTestPath } from "./diff.ts";
export type { AddedLine, DiffFile, ParsedDiff } from "./diff.ts";
export { BUILTIN_RULES, scanFile } from "./rules.ts";
export type { Finding, Rule, Severity } from "./rules.ts";
export { ExtensionRegistry } from "./extensions.ts";
export type { PromptTemplate } from "./extensions.ts";
export { buildReviewPrompt, DEFAULT_INSTRUCTIONS } from "./prompt.ts";
export type { PromptOptions } from "./prompt.ts";
export { reviewChange } from "./review.ts";
export type { ReviewResult, ReviewOptions, Verdict } from "./review.ts";
export { reportMarkdown, reportJson } from "./report.ts";
export { buildQuickstart } from "./quickstart.ts";
export type { EndpointSpec, HttpMethod, AuthScheme, Quickstart } from "./quickstart.ts";
export { summarizeFeedback, improvementBacklog } from "./feedback.ts";
export type { DeveloperFeedback, AreaSummary, BacklogItem, TagCount } from "./feedback.ts";
