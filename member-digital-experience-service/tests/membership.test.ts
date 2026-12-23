import { test } from "node:test";
import assert from "node:assert/strict";
import {
  accrueRewards, engagementScore, retentionRisk, assignVariant,
  experimentImpact, TtlCache, benefitsSummary, type Member,
} from "../src/membership.ts";

const basic: Member = { id: "m1", tier: "basic", points: 100, lastActiveDaysAgo: 0, transactions30d: 25 };
const premium: Member = { id: "m2", tier: "premium", points: 500, lastActiveDaysAgo: 20, transactions30d: 2 };

test("rewards accrue by category rate", () => {
  const r = accrueRewards(basic, "groceries", 100, 0);
  assert.equal(r.pointsEarned, 300);
  assert.equal(r.newBalance, 400);
  assert.equal(r.capped, false);
});

test("premium tier multiplier applies", () => {
  const r = accrueRewards(premium, "other", 100, 0);
  assert.equal(r.pointsEarned, 150);
});

test("monthly cap limits accrual", () => {
  const r = accrueRewards(basic, "groceries", 1000, 2900);
  assert.equal(r.pointsEarned, 100);
  assert.equal(r.capped, true);
});

test("unknown category falls back to other rate", () => {
  assert.equal(accrueRewards(basic, "travel", 50, 0).pointsEarned, 50);
});

test("negative amount rejected", () => {
  assert.throws(() => accrueRewards(basic, "gas", -1, 0));
});

test("engagement score combines recency and frequency", () => {
  assert.equal(engagementScore(basic), 100);
  assert.equal(engagementScore(premium), 14);
});

test("retention risk bands", () => {
  assert.equal(retentionRisk(basic), "low");
  assert.equal(retentionRisk(premium), "high");
  assert.equal(retentionRisk({ ...basic, lastActiveDaysAgo: 10, transactions30d: 5 }), "medium");
});

test("experiment assignment is deterministic", () => {
  const a = assignVariant("m1", "rewards-v2", ["control", "treatment"]);
  const b = assignVariant("m1", "rewards-v2", ["control", "treatment"]);
  assert.equal(a, b);
  assert.ok(["control", "treatment"].includes(a));
});

test("experiment impact lift", () => {
  const r = experimentImpact({ users: 1000, retained: 600 }, { users: 1000, retained: 660 });
  assert.ok(Math.abs(r.liftPoints - 6) < 1e-9);
});

test("ttl cache hit miss expiry invalidate", () => {
  let now = 0;
  const cache = new TtlCache<string>(1000, () => now);
  cache.set("k", "v");
  assert.equal(cache.get("k"), "v");
  now = 2000;
  assert.equal(cache.get("k"), undefined);
  cache.set("k", "v2");
  cache.invalidate("k");
  assert.equal(cache.get("k"), undefined);
  assert.equal(cache.hits, 1);
  assert.equal(cache.misses, 2);
});

test("benefits summary shape for mobile API", () => {
  const s = benefitsSummary(basic, "rewards-v2");
  assert.equal(s.memberId, "m1");
  assert.equal(s.engagementScore, 100);
  assert.equal(s.retentionRisk, "low");
});
