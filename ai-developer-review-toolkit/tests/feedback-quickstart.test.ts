// Tests for the DevEx additions: first-call quickstarts and the
// developer-feedback → improvement-backlog loop.
import test from "node:test";
import assert from "node:assert/strict";
import { buildQuickstart, type EndpointSpec } from "../src/quickstart.ts";
import { summarizeFeedback, improvementBacklog, type DeveloperFeedback } from "../src/feedback.ts";

const SPEC: EndpointSpec = {
  name: "Search the web",
  method: "POST",
  path: "/v1/search",
  baseUrl: "https://api.parallel.ai/",
  auth: "api-key",
  description: "Run a web search and get structured results back.",
  exampleBody: { objective: "Find the Parallel pricing page", max_results: 5 },
  exampleResponse: { results: [{ title: "Pricing", url: "https://parallel.ai/pricing" }] },
};

test("quickstart builds a curl call with the API key header", () => {
  const q = buildQuickstart(SPEC);
  assert.match(q.curl, /curl -X POST "https:\/\/api\.parallel\.ai\/v1\/search"/);
  assert.match(q.curl, /X-Api-Key: \$PARALLEL_API_KEY/);
  assert.match(q.curl, /"objective":"Find the Parallel pricing page"/);
});

test("quickstart fetch snippet carries the same endpoint and body", () => {
  const q = buildQuickstart(SPEC);
  assert.match(q.fetchSnippet, /fetch\("https:\/\/api\.parallel\.ai\/v1\/search"/);
  assert.match(q.fetchSnippet, /method: "POST"/);
  assert.match(q.fetchSnippet, /X-Api-Key/);
});

test("quickstart markdown walks a developer from key to first call", () => {
  const q = buildQuickstart(SPEC);
  assert.equal(q.title, "Quickstart — Search the web");
  assert.match(q.markdown, /## 1\. Get an API key/);
  assert.match(q.markdown, /## 2\. Make your first call/);
  assert.match(q.markdown, /## 3\. The same call in JavaScript/);
  assert.match(q.markdown, /"title": "Pricing"/);
});

test("quickstart rejects a path without a leading slash and a bad base URL", () => {
  assert.throws(() => buildQuickstart({ ...SPEC, path: "v1/search" }), /must start with "\/"/);
  assert.throws(() => buildQuickstart({ ...SPEC, baseUrl: "api.parallel.ai" }), /must start with http/);
  assert.throws(() => buildQuickstart({ ...SPEC, method: "FETCH" as never }), /Unsupported method/);
});

test("quickstart with no auth omits key headers and says so", () => {
  const q = buildQuickstart({ ...SPEC, auth: "none", exampleBody: undefined });
  assert.doesNotMatch(q.curl, /Api-Key|Authorization/);
  assert.match(q.markdown, /No authentication is needed/);
});

const FEEDBACK: DeveloperFeedback[] = [
  { developer: "dev-a", area: "onboarding", rating: 2, tags: ["unclear-errors", "slow-first-call"], note: "First call took an hour." },
  { developer: "dev-b", area: "onboarding", rating: 3, tags: ["unclear-errors"], note: "Error message did not say what was wrong." },
  { developer: "dev-c", area: "onboarding", rating: 4, tags: ["slow-first-call"] },
  { developer: "dev-d", area: "billing", rating: 5, tags: ["clear-invoice"] },
  { developer: "dev-e", area: "billing", rating: 5, tags: ["fast-refund"] },
];

test("feedback summary ranks the worst-rated area first with tag counts", () => {
  const summary = summarizeFeedback(FEEDBACK);
  assert.equal(summary[0].area, "onboarding");
  assert.equal(summary[0].count, 3);
  assert.equal(summary[0].avgRating, 3);
  assert.equal(summary[0].topTags[0].count, 2);
  assert.deepEqual(
    summary[0].topTags.map((t) => t.tag).sort(),
    ["slow-first-call", "unclear-errors"],
  );
  assert.equal(summary[1].area, "billing");
  assert.equal(summary[1].avgRating, 5);
});

test("backlog flags low-rated areas and recurring tags, not happy areas", () => {
  const backlog = improvementBacklog(FEEDBACK);
  assert.equal(backlog.length, 1);
  assert.equal(backlog[0].area, "onboarding");
  assert.match(backlog[0].reason, /average rating 3\/5/);
  assert.match(backlog[0].reason, /"unclear-errors" recurs 2 times/);
});

test("backlog stays empty when every area rates well and no tag recurs", () => {
  const happy: DeveloperFeedback[] = [
    { developer: "dev-a", area: "docs", rating: 5, tags: ["clear"] },
    { developer: "dev-b", area: "docs", rating: 4, tags: ["fast"] },
  ];
  assert.deepEqual(improvementBacklog(happy), []);
});

test("feedback rejects a rating outside 1-5", () => {
  assert.throws(
    () => summarizeFeedback([{ developer: "x", area: "docs", rating: 6, tags: [] }]),
    /Rating must be an integer 1-5/,
  );
});
