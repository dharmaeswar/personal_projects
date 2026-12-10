import assert from "node:assert/strict";
import test from "node:test";
import { loadConfig } from "../src/config.ts";
import { createServices } from "../src/services.ts";
import { validateAppointment, validateMember, validateRefill } from "../src/validation.ts";

function fresh() {
  return createServices(loadConfig());
}

async function seedMember(services: ReturnType<typeof createServices>) {
  return services.memberService.createMember({
    memberNumber: "MBR-000301",
    firstName: "Jordan",
    lastName: "Reyes",
    dateOfBirth: "1988-09-03",
    carePrograms: ["annual-wellness"],
  });
}

test("creating a member publishes member.created and warms the cache", async () => {
  const services = fresh();
  const seen: string[] = [];
  services.bus.subscribe("member-events", (event) => {
    seen.push(event.type);
  });
  const member = await seedMember(services);
  assert.deepEqual(seen, ["member.created"]);
  assert.equal(services.cache.stats().keys, 1);
  assert.equal(services.memberService.getMember(member.id).memberNumber, "MBR-000301");
});

test("getting an unknown member is a 404", () => {
  const services = fresh();
  assert.throws(() => services.memberService.getMember("mbr-999999"), (error: unknown) => {
    const err = error as { status?: number };
    return err.status === 404;
  });
});

test("search finds members by name and by care program", async () => {
  const services = fresh();
  const member = await seedMember(services);
  assert.deepEqual(
    services.memberService.searchMembers("reyes").map((m) => m.id),
    [member.id],
  );
  assert.deepEqual(
    services.memberService.searchMembers("annual wellness").map((m) => m.id),
    [member.id],
  );
  assert.deepEqual(services.memberService.searchMembers("diabetes"), []);
});

test("booking an overlapping appointment is a 409 conflict", async () => {
  const services = fresh();
  const member = await seedMember(services);
  const first = await services.appointmentService.bookAppointment({
    memberId: member.id,
    startsAt: "2026-12-15T14:00:00.000Z",
    endsAt: "2026-12-15T14:30:00.000Z",
    visitType: "annual-wellness",
    location: "Scottsdale clinic",
  });
  assert.equal(first.status, "booked");
  await assert.rejects(
    () =>
      services.appointmentService.bookAppointment({
        memberId: member.id,
        startsAt: "2026-12-15T14:15:00.000Z",
        endsAt: "2026-12-15T14:45:00.000Z",
        visitType: "follow-up",
        location: "Scottsdale clinic",
      }),
    (error: unknown) => {
      const err = error as { status?: number };
      return err.status === 409;
    },
  );
});

test("a cancelled appointment frees the slot and cannot cancel twice", async () => {
  const services = fresh();
  const member = await seedMember(services);
  const appointment = await services.appointmentService.bookAppointment({
    memberId: member.id,
    startsAt: "2026-12-15T14:00:00.000Z",
    endsAt: "2026-12-15T14:30:00.000Z",
    visitType: "annual-wellness",
    location: "Scottsdale clinic",
  });
  const cancelled = await services.appointmentService.cancelAppointment(appointment.id);
  assert.equal(cancelled.status, "cancelled");
  await assert.rejects(
    () => services.appointmentService.cancelAppointment(appointment.id),
    (error: unknown) => {
      const err = error as { status?: number };
      return err.status === 409;
    },
  );
  const rebooked = await services.appointmentService.bookAppointment({
    memberId: member.id,
    startsAt: "2026-12-15T14:00:00.000Z",
    endsAt: "2026-12-15T14:30:00.000Z",
    visitType: "annual-wellness",
    location: "Scottsdale clinic",
  });
  assert.equal(rebooked.status, "booked");
});

test("booking for an unknown member is a 404", async () => {
  const services = fresh();
  await assert.rejects(
    () =>
      services.appointmentService.bookAppointment({
        memberId: "mbr-999999",
        startsAt: "2026-12-15T14:00:00.000Z",
        endsAt: "2026-12-15T14:30:00.000Z",
        visitType: "annual-wellness",
        location: "Scottsdale clinic",
      }),
    (error: unknown) => {
      const err = error as { status?: number };
      return err.status === 404;
    },
  );
});

test("refill decrements remaining refills and publishes an event", async () => {
  const services = fresh();
  const member = await seedMember(services);
  const events: string[] = [];
  services.bus.subscribe("member-events", (event) => {
    events.push(event.type);
  });
  const rx = services.prescriptions.create({
    memberId: member.id,
    drugName: "Lisinopril",
    strength: "10mg",
    daysSupply: 30,
    refillsRemaining: 1,
  });
  const filled = await services.prescriptionService.requestRefill(rx.id, 30);
  assert.equal(filled.refillsRemaining, 0);
  assert.equal(filled.refills[0]?.status, "requested");
  assert.ok(events.includes("prescription.refill_requested"));
});

test("refill with no refills remaining is a 409 and records a denial", async () => {
  const services = fresh();
  const member = await seedMember(services);
  const rx = services.prescriptions.create({
    memberId: member.id,
    drugName: "Lisinopril",
    strength: "10mg",
    daysSupply: 30,
    refillsRemaining: 0,
  });
  await assert.rejects(
    () => services.prescriptionService.requestRefill(rx.id, 30),
    (error: unknown) => {
      const err = error as { status?: number };
      return err.status === 409;
    },
  );
  assert.equal(services.prescriptions.findById(rx.id)?.refills[0]?.status, "denied");
});

test("refill quantity above the days supply is a 422 and records a denial", async () => {
  const services = fresh();
  const member = await seedMember(services);
  const rx = services.prescriptions.create({
    memberId: member.id,
    drugName: "Lisinopril",
    strength: "10mg",
    daysSupply: 30,
    refillsRemaining: 2,
  });
  await assert.rejects(
    () => services.prescriptionService.requestRefill(rx.id, 90),
    (error: unknown) => {
      const err = error as { status?: number };
      return err.status === 422;
    },
  );
  assert.equal(services.prescriptions.findById(rx.id)?.refillsRemaining, 2);
});

test("validators list every problem in a bad payload", () => {
  assert.deepEqual(validateMember({}), [
    "memberNumber is required",
    "firstName is required",
    "lastName is required",
    "dateOfBirth must be YYYY-MM-DD",
  ]);
  assert.deepEqual(validateMember({ dateOfBirth: "03/09/1988" }), [
    "memberNumber is required",
    "firstName is required",
    "lastName is required",
    "dateOfBirth must be YYYY-MM-DD",
  ]);
  assert.deepEqual(validateAppointment({ startsAt: "2026-12-15T14:30:00Z", endsAt: "2026-12-15T14:00:00Z" }), [
    "memberId is required",
    "endsAt must be after startsAt",
    "visitType is required",
    "location is required",
  ]);
  assert.deepEqual(validateRefill({ quantity: 0 }), ["quantity must be a positive integer"]);
  assert.deepEqual(validateRefill({ quantity: 1.5 }), ["quantity must be a positive integer"]);
  assert.deepEqual(validateMember(null), ["body must be a JSON object"]);
  assert.deepEqual(
    validateMember({
      memberNumber: "MBR-1",
      firstName: "A",
      lastName: "B",
      dateOfBirth: "1990-01-01",
      carePrograms: ["annual-wellness"],
    }),
    [],
  );
});

test("config reads the environment with local defaults", () => {
  const config = loadConfig({ ...process.env, PORT: "9090", GOOGLE_CLOUD_PROJECT: "cvs-demo" });
  assert.equal(config.port, 9090);
  assert.equal(config.gcpProject, "cvs-demo");
  assert.equal(config.pubsubTopic, "member-events");
  const fallback = loadConfig({ ...process.env, PORT: "not-a-number" });
  assert.equal(fallback.port, 8080);
});
