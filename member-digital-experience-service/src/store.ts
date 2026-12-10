/**
 * Data layer. Each store keeps the interface of the production store it
 * stands in for, with an in-memory implementation so the service runs and
 * tests anywhere:
 *
 * - MemberRepository: PostgreSQL-shaped (relational rows, id lookup,
 *   LIKE-style name search, unique member number).
 * - PrescriptionStore: MongoDB-shaped document store (one document per
 *   prescription, nested refill history, query by member id).
 * - MemberCache: Redis-shaped cache (string values, TTL expiry, hit/miss
 *   counters) fronting the repository.
 * - MemberSearchIndex: OpenSearch-shaped inverted index over member name
 *   and care-program keywords.
 *
 * No live PostgreSQL, Redis, OpenSearch, or MongoDB deployment is claimed.
 * All member data in this repo is synthetic seed data.
 */

export interface Member {
  id: string;
  memberNumber: string;
  firstName: string;
  lastName: string;
  dateOfBirth: string;
  carePrograms: string[];
  createdAt: string;
}

export interface Appointment {
  id: string;
  memberId: string;
  startsAt: string;
  endsAt: string;
  visitType: string;
  location: string;
  status: "booked" | "cancelled" | "completed";
}

export interface Refill {
  requestedAt: string;
  quantity: number;
  status: "requested" | "ready" | "denied";
}

export interface Prescription {
  id: string;
  memberId: string;
  drugName: string;
  strength: string;
  daysSupply: number;
  refillsRemaining: number;
  refills: Refill[];
}

export class MemberRepository {
  private rows = new Map<string, Member>();
  private byNumber = new Map<string, string>();
  private counter = 0;

  create(input: Omit<Member, "id" | "createdAt">): Member {
    if (this.byNumber.has(input.memberNumber)) {
      throw new Error(`memberNumber ${input.memberNumber} already exists`);
    }
    const member: Member = {
      ...input,
      id: `mbr-${String((this.counter += 1)).padStart(6, "0")}`,
      createdAt: new Date().toISOString(),
    };
    this.rows.set(member.id, member);
    this.byNumber.set(member.memberNumber, member.id);
    return member;
  }

  findById(id: string): Member | undefined {
    return this.rows.get(id);
  }

  findByNumber(memberNumber: string): Member | undefined {
    const id = this.byNumber.get(memberNumber);
    return id === undefined ? undefined : this.rows.get(id);
  }

  /** LIKE-style case-insensitive substring search over first/last name. */
  searchByName(query: string): Member[] {
    const needle = query.trim().toLowerCase();
    if (needle === "") return [];
    return [...this.rows.values()].filter((m) =>
      `${m.firstName} ${m.lastName}`.toLowerCase().includes(needle),
    );
  }

  count(): number {
    return this.rows.size;
  }
}

export class AppointmentStore {
  private rows = new Map<string, Appointment>();
  private counter = 0;

  create(input: Omit<Appointment, "id" | "status">): Appointment {
    const appointment: Appointment = {
      ...input,
      id: `apt-${String((this.counter += 1)).padStart(6, "0")}`,
      status: "booked",
    };
    this.rows.set(appointment.id, appointment);
    return appointment;
  }

  findById(id: string): Appointment | undefined {
    return this.rows.get(id);
  }

  /** All booked appointments for a member that overlap [startsAt, endsAt). */
  overlapping(memberId: string, startsAt: string, endsAt: string): Appointment[] {
    return [...this.rows.values()].filter(
      (a) =>
        a.memberId === memberId &&
        a.status === "booked" &&
        a.startsAt < endsAt &&
        startsAt < a.endsAt,
    );
  }

  listForMember(memberId: string): Appointment[] {
    return [...this.rows.values()]
      .filter((a) => a.memberId === memberId)
      .sort((a, b) => a.startsAt.localeCompare(b.startsAt));
  }

  update(appointment: Appointment): void {
    this.rows.set(appointment.id, appointment);
  }
}

export class PrescriptionStore {
  private docs = new Map<string, Prescription>();
  private counter = 0;

  create(input: Omit<Prescription, "id" | "refills">): Prescription {
    const doc: Prescription = { ...input, id: `rx-${String((this.counter += 1)).padStart(6, "0")}`, refills: [] };
    this.docs.set(doc.id, doc);
    return doc;
  }

  findById(id: string): Prescription | undefined {
    return this.docs.get(id);
  }

  findByMember(memberId: string): Prescription[] {
    return [...this.docs.values()].filter((d) => d.memberId === memberId);
  }
}

export interface CacheStats {
  hits: number;
  misses: number;
  keys: number;
}

export class MemberCache {
  private entries = new Map<string, { value: string; expiresAt: number }>();
  private hits = 0;
  private misses = 0;
  private ttlSeconds: number;

  constructor(ttlSeconds: number = 300) {
    this.ttlSeconds = ttlSeconds;
  }

  get(key: string): string | undefined {
    const entry = this.entries.get(key);
    if (entry === undefined || Date.now() > entry.expiresAt) {
      if (entry !== undefined) this.entries.delete(key);
      this.misses += 1;
      return undefined;
    }
    this.hits += 1;
    return entry.value;
  }

  set(key: string, value: string, ttlSeconds: number = this.ttlSeconds): void {
    this.entries.set(key, { value, expiresAt: Date.now() + ttlSeconds * 1000 });
  }

  invalidate(key: string): void {
    this.entries.delete(key);
  }

  stats(): CacheStats {
    return { hits: this.hits, misses: this.misses, keys: this.entries.size };
  }
}

export class MemberSearchIndex {
  private index = new Map<string, Set<string>>();

  private static tokens(member: Member): string[] {
    const text = [member.firstName, member.lastName, ...member.carePrograms].join(" ").toLowerCase();
    return [...new Set(text.split(/[^a-z0-9]+/).filter((t) => t.length > 1))];
  }

  add(member: Member): void {
    for (const token of MemberSearchIndex.tokens(member)) {
      const ids = this.index.get(token) ?? new Set<string>();
      ids.add(member.id);
      this.index.set(token, ids);
    }
  }

  /** AND-match across query tokens: every token must appear in the member. */
  search(query: string): string[] {
    const tokens = query.toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length > 1);
    if (tokens.length === 0) return [];
    let result: Set<string> | undefined;
    for (const token of tokens) {
      const ids = this.index.get(token);
      if (ids === undefined) return [];
      result = result === undefined ? new Set(ids) : new Set([...result].filter((id) => ids.has(id)));
    }
    return [...(result ?? [])];
  }
}
