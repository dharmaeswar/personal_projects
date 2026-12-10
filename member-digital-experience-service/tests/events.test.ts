import assert from "node:assert/strict";
import test from "node:test";
import { EventBus } from "../src/events.ts";

test("publish delivers to every subscriber on the topic", async () => {
  const bus = new EventBus();
  const received: string[] = [];
  bus.subscribe("member-events", (event) => {
    received.push(event.type);
  });
  bus.subscribe("member-events", (event) => {
    received.push(`second:${event.type}`);
  });
  const event = await bus.publish("member-events", "member.created", { memberId: "mbr-1" });
  assert.equal(event.topic, "member-events");
  assert.equal(event.type, "member.created");
  assert.equal(event.attempt, 1);
  assert.deepEqual(received, ["member.created", "second:member.created"]);
});

test("publish to a topic with no subscribers still returns the event", async () => {
  const bus = new EventBus();
  const event = await bus.publish("member-events", "member.created", { memberId: "mbr-1" });
  assert.equal(event.type, "member.created");
  assert.equal(bus.subscriberCount("member-events"), 0);
});

test("a failing handler is retried and then dead-lettered", async () => {
  const bus = new EventBus();
  let attempts = 0;
  bus.subscribe("member-events", () => {
    attempts += 1;
    throw new Error("downstream unavailable");
  });
  await bus.publish("member-events", "appointment.booked", { appointmentId: "apt-1" });
  assert.equal(attempts, 3);
  const dead = bus.deadLetters();
  assert.equal(dead.length, 1);
  assert.equal(dead[0]?.event.type, "appointment.booked");
  assert.match(dead[0]?.error ?? "", /downstream unavailable/);
});

test("a handler that fails once then succeeds is not dead-lettered", async () => {
  const bus = new EventBus();
  let attempts = 0;
  bus.subscribe("member-events", () => {
    attempts += 1;
    if (attempts === 1) throw new Error("transient failure");
  });
  await bus.publish("member-events", "member.created", { memberId: "mbr-2" });
  assert.equal(attempts, 2);
  assert.equal(bus.deadLetters().length, 0);
});

test("events on other topics do not reach a subscriber", async () => {
  const bus = new EventBus();
  const received: string[] = [];
  bus.subscribe("member-events", (event) => {
    received.push(event.type);
  });
  await bus.publish("billing-events", "invoice.issued", { invoiceId: "inv-1" });
  assert.deepEqual(received, []);
  assert.equal(bus.subscriberCount("member-events"), 1);
  assert.equal(bus.subscriberCount("billing-events"), 0);
});

test("clearDeadLetters empties the dead-letter queue", async () => {
  const bus = new EventBus();
  bus.subscribe("member-events", () => {
    throw new Error("always fails");
  });
  await bus.publish("member-events", "member.created", { memberId: "mbr-3" });
  assert.equal(bus.deadLetters().length, 1);
  bus.clearDeadLetters();
  assert.equal(bus.deadLetters().length, 0);
});
