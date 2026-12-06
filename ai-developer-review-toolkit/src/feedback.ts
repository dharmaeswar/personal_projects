// Developer feedback → improvement backlog.
// A DevEx team talks to developers, records where they get stuck, and turns
// that feedback into improvements. This module is the bookkeeping for that
// loop: raw feedback records roll up per area, and the backlog ranks areas
// by low ratings and recurring tags — a tag only becomes guidance when it
// recurs. Pure functions, no network, no storage.
export interface DeveloperFeedback {
  developer: string;
  area: string;
  rating: number;
  tags: string[];
  note?: string;
}

export interface TagCount {
  tag: string;
  count: number;
}

export interface AreaSummary {
  area: string;
  count: number;
  avgRating: number;
  topTags: TagCount[];
}

export interface BacklogItem {
  area: string;
  reason: string;
  evidence: string;
}

export function summarizeFeedback(records: DeveloperFeedback[]): AreaSummary[] {
  for (const r of records) {
    if (!Number.isInteger(r.rating) || r.rating < 1 || r.rating > 5) {
      throw new Error(`Rating must be an integer 1-5, got ${r.rating} for ${r.developer}`);
    }
    if (!r.area.trim()) throw new Error("Feedback area is required");
  }
  const byArea = new Map<string, DeveloperFeedback[]>();
  for (const r of records) {
    const list = byArea.get(r.area) ?? [];
    list.push(r);
    byArea.set(r.area, list);
  }
  const out: AreaSummary[] = [];
  for (const [area, list] of byArea) {
    const total = list.reduce((sum, r) => sum + r.rating, 0);
    const tagCounts = new Map<string, number>();
    for (const r of list) for (const t of r.tags) tagCounts.set(t, (tagCounts.get(t) ?? 0) + 1);
    const topTags = [...tagCounts.entries()]
      .map(([tag, count]) => ({ tag, count }))
      .sort((a, b) => b.count - a.count || a.tag.localeCompare(b.tag));
    out.push({ area, count: list.length, avgRating: Math.round((total / list.length) * 100) / 100, topTags });
  }
  // Worst-rated first; ties broken by more reports.
  out.sort((a, b) => a.avgRating - b.avgRating || b.count - a.count);
  return out;
}

export function improvementBacklog(
  records: DeveloperFeedback[],
  opts: { maxRating?: number; minTagCount?: number } = {},
): BacklogItem[] {
  const maxRating = opts.maxRating ?? 3;
  const minTagCount = opts.minTagCount ?? 2;
  const items: BacklogItem[] = [];
  for (const s of summarizeFeedback(records)) {
    const recurring = s.topTags.filter((t) => t.count >= minTagCount);
    if (s.avgRating <= maxRating || recurring.length > 0) {
      const reasons: string[] = [];
      if (s.avgRating <= maxRating) reasons.push(`average rating ${s.avgRating}/5 across ${s.count} report(s)`);
      for (const t of recurring) reasons.push(`"${t.tag}" recurs ${t.count} times`);
      items.push({
        area: s.area,
        reason: reasons.join("; "),
        evidence: `${s.count} report(s), avg ${s.avgRating}/5, top tags: ${s.topTags
          .slice(0, 3)
          .map((t) => `${t.tag} (${t.count})`)
          .join(", ")}`,
      });
    }
  }
  return items;
}
