import assert from "node:assert/strict";
import test from "node:test";
import {
  AppointmentStore,
  MemberCache,
  MemberRepository,
  MemberSearchIndex,
  PrescriptionStore,
} from "../src/store.ts";

function seedMember(repo: MemberRepository) {
  return repo.create({
    memberNumber: "MBR-000201",
    firstName: "Jordan",
    lastName: "Reyes",
    dateOfBirth: "1988-09-03",
    carePrograms: ["annual-wellness"],
  });
}

test("repository assigns ids and enforces unique member numbers", () => {
  const repo = new MemberRepository();
  const member = seedMember(repo);
  assert.match(member.id, /^mbr-/);
  assert.equal(repo.count(), 1);
  assert.equal(repo.findByNumber("MBR-000201")?.id, member.id);
  assert.throws(
    () =>
      repo.create({
        memberNumber: "MBR-000201",
        firstName: "Sam",
        lastName: "Lee",
        dateOfBirth: "1995-01-01",
        carePrograms: [],
      }),
    /already exists/,
  );
});

test("repository name search is case-insensitive and substring-based", () => {
  const repo = new MemberRepository();
  seedMember(repo);
  repo.create({
    memberNumber: "MBR-000202",
    firstName: "Ada",
    lastName: "Osei",
    dateOfBirth: "1990-04-12",
    carePrograms: ["diabetes-care"],
  });
  assert.equal(repo.searchByName("rey").length, 1);
  assert.equal(repo.searchByName("ADA").length, 1);
  assert.equal(repo.searchByName("nobody").length, 0);
  assert.equal(repo.searchByName("").length, 0);
});

test("appointment store finds overlaps only for booked appointments", () => {
  const store = new AppointmentStore();
  const booked = store.create({
    memberId: "mbr-000001",
    startsAt: "2026-12-15T14:00:00.000Z",
    endsAt: "2026-12-15T14:30:00.000Z",
    visitType: "annual-wellness",
    location: "Scottsdale clinic",
  });
  assert.equal(booked.status, "booked");
  assert.equal(
    store.overlapping("mbr-000001", "2026-12-15T14:15:00.000Z", "2026-12-15T14:45:00.000Z").length,
    1,
  );
  // Touching the boundary is not an overlap.
  assert.equal(
    store.overlapping("mbr-000001", "2026-12-15T14:30:00.000Z", "2026-12-15T15:00:00.000Z").length,
    0,
  );
  // Another member's appointment never clashes.
  assert.equal(
    store.overlapping("mbr-000002", "2026-12-15T14:15:00.000Z", "2026-12-15T14:45:00.000Z").length,
    0,
  );
  booked.status = "cancelled";
  store.update(booked);
  assert.equal(
    store.overlapping("mbr-000001", "2026-12-15T14:15:00.000Z", "2026-12-15T14:45:00.000Z").length,
    0,
  );
});

test("appointment list for a member is sorted by start time", () => {
  const store = new AppointmentStore();
  store.create({
    memberId: "mbr-000001",
    startsAt: "2026-12-16T10:00:00.000Z",
    endsAt: "2026-12-16T10:30:00.000Z",
    visitType: "follow-up",
    location: "Clinic A",
  });
  store.create({
    memberId: "mbr-000001",
    startsAt: "2026-12-15T09:00:00.000Z",
    endsAt: "2026-12-15T09:30:00.000Z",
    visitType: "annual-wellness",
    location: "Clinic A",
  });
  const listed = store.listForMember("mbr-000001");
  assert.equal(listed.length, 2);
  assert.ok((listed[0]?.startsAt ?? "") < (listed[1]?.startsAt ?? ""));
});

test("prescription store keeps refill history per document", () => {
  const store = new PrescriptionStore();
  const rx = store.create({
    memberId: "mbr-000001",
    drugName: "Lisinopril",
    strength: "10mg",
    daysSupply: 30,
    refillsRemaining: 2,
  });
  assert.deepEqual(rx.refills, []);
  assert.equal(store.findByMember("mbr-000001").length, 1);
  assert.equal(store.findByMember("mbr-000002").length, 0);
  assert.equal(store.findById("rx-999999"), undefined);
});

test("cache returns values until the TTL expires, then misses", async () => {
  const cache = new MemberCache(1);
  assert.equal(cache.get("mbr-1"), undefined);
  cache.set("mbr-1", JSON.stringify({ id: "mbr-1" }));
  assert.equal(JSON.parse(cache.get("mbr-1") ?? "{}").id, "mbr-1");
  const before = cache.stats();
  assert.equal(before.hits, 1);
  assert.equal(before.misses, 1);
  await new Promise((resolve) => setTimeout(resolve, 1100));
  assert.equal(cache.get("mbr-1"), undefined);
  cache.set("mbr-2", "v", 300);
  cache.invalidate("mbr-2");
  assert.equal(cache.get("mbr-2"), undefined);
});

test("search index AND-matches tokens across name and care programs", () => {
  const repo = new MemberRepository();
  const index = new MemberSearchIndex();
  const member = seedMember(repo);
  repo.create({
    memberNumber: "MBR-000202",
    firstName: "Ada",
    lastName: "Osei",
    dateOfBirth: "1990-04-12",
    carePrograms: ["diabetes-care"],
  });
  index.add(member);
  index.add(repo.findByNumber("MBR-000202")!);
  assert.deepEqual(index.search("jordan reyes"), [member.id]);
  assert.deepEqual(index.search("annual wellness"), [member.id]);
  assert.deepEqual(index.search("jordan diabetes"), []);
  assert.deepEqual(index.search(""), []);
});
