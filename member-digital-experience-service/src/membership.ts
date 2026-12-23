// Membership experience: rewards, engagement, retention, experimentation.
// Full-stack membership features shaped like a fintech member app backend:
// design APIs for benefits/rewards, cache hot member state, and measure
// impact with deterministic experiment assignment. Synthetic data only.

export interface Member {
  id: string;
  tier: "basic" | "plus" | "premium";
  points: number;
  lastActiveDaysAgo: number;
  transactions30d: number;
}

export interface RewardRule {
  category: string;
  pointsPerDollar: number;
  capPerMonth: number;
}

export const REWARD_RULES: RewardRule[] = [
  { category: "groceries", pointsPerDollar: 3, capPerMonth: 3000 },
  { category: "gas", pointsPerDollar: 2, capPerMonth: 2000 },
  { category: "other", pointsPerDollar: 1, capPerMonth: 10000 },
];

export function accrueRewards(
  member: Member,
  category: string,
  amountDollars: number,
  earnedThisMonth: number,
): { pointsEarned: number; newBalance: number; capped: boolean } {
  if (amountDollars < 0) throw new Error("amount must be non-negative");
  const rule = REWARD_RULES.find((r) => r.category === category) ??
    REWARD_RULES[REWARD_RULES.length - 1];
  const tierMultiplier = member.tier === "premium" ? 1.5 : member.tier === "plus" ? 1.25 : 1;
  const raw = Math.floor(amountDollars * rule.pointsPerDollar * tierMultiplier);
  const room = Math.max(0, rule.capPerMonth - earnedThisMonth);
  const pointsEarned = Math.min(raw, room);
  return { pointsEarned, newBalance: member.points + pointsEarned, capped: pointsEarned < raw };
}

export function engagementScore(member: Member): number {
  // Metrics-driven engagement: recency + frequency, 0..100.
  const recency = Math.max(0, 50 - member.lastActiveDaysAgo * 2);
  const frequency = Math.min(50, member.transactions30d * 2);
  return recency + frequency;
}

export function retentionRisk(member: Member): "low" | "medium" | "high" {
  const score = engagementScore(member);
  if (score >= 60) return "low";
  if (score >= 30) return "medium";
  return "high";
}

// Deterministic experiment bucketing (experimentation framework shape):
// same member always lands in the same variant for a given experiment.
export function assignVariant(memberId: string, experiment: string, variants: string[]): string {
  if (variants.length === 0) throw new Error("need at least one variant");
  let hash = 0;
  const key = `${experiment}:${memberId}`;
  for (let i = 0; i < key.length; i++) {
    hash = (hash * 31 + key.charCodeAt(i)) >>> 0;
  }
  return variants[hash % variants.length];
}

export function experimentImpact(
  control: { users: number; retained: number },
  treatment: { users: number; retained: number },
): { controlRate: number; treatmentRate: number; liftPoints: number } {
  if (control.users === 0 || treatment.users === 0) throw new Error("users must be positive");
  const controlRate = control.retained / control.users;
  const treatmentRate = treatment.retained / treatment.users;
  return { controlRate, treatmentRate, liftPoints: (treatmentRate - controlRate) * 100 };
}

// TTL cache for hot member-experience state (caching systems shape).
export class TtlCache<V> {
  private store = new Map<string, { value: V; expiresAt: number }>();
  hits = 0;
  misses = 0;
  private ttlMs: number;
  private now: () => number;
  constructor(ttlMs: number, now: () => number = Date.now) {
    this.ttlMs = ttlMs;
    this.now = now;
  }
  get(key: string): V | undefined {
    const entry = this.store.get(key);
    if (!entry || entry.expiresAt <= this.now()) {
      this.misses++;
      if (entry) this.store.delete(key);
      return undefined;
    }
    this.hits++;
    return entry.value;
  }
  set(key: string, value: V): void {
    this.store.set(key, { value, expiresAt: this.now() + this.ttlMs });
  }
  invalidate(key: string): void {
    this.store.delete(key);
  }
}

// API design shape: member benefits summary for the mobile app surface.
export function benefitsSummary(member: Member, experiment: string) {
  return {
    memberId: member.id,
    tier: member.tier,
    points: member.points,
    engagementScore: engagementScore(member),
    retentionRisk: retentionRisk(member),
    variant: assignVariant(member.id, experiment, ["control", "treatment"]),
  };
}
